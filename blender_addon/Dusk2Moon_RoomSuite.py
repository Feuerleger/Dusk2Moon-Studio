bl_info = {
    "name": "Dusk2Moon Room Suite (TP GC/Wii)",
    "author": "Feuerleger",
    "version": (1, 2, 1, 1),
    "blender": (5, 3, 0),
    "location": "View3D > Sidebar (N) > Dusk2Moon",
    "description": "Importiert direkt .arc-Archive (inkl. Yaz0) und exportiert model.bmd, room.kcl, room.dzr und room.plc",
    "category": "Import-Export",
}

import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from io import BytesIO
import copy
import bmesh
import bpy
from mathutils import Euler, Vector

_D2M_LANG_CACHE = {"lang": "", "strings": {}}

DEFAULT_TOOL_PATHS = {
    "wszst": "",
    "superbmd": "",
}

ACTOR_TO_ARCHIVE = {
    "carry00": "J_tubo_0",
    "carry01": "O_tuboB",
    "carry02": "Kkiba_00",
    "carry04": "J_dokuro",
    "carry05": "J_taru00",
    "carry06": "O_tuboS",
    "carry07": "J_tubo_0",
    "carry08": "K_tubo02",
    "carry09": "D_aotubo",
    "Pumpkin": "pumpkin",
    "BbKago": "BbKago",
    "OnKago": "OnKago",
    "tboxA0": "Dalways",
    "tboxB0": "Dalways",
    "tboxC0": "Dalways",
    "candlL2": "L2candl",
    "candlL3": "L3candl",
    "E_oc": "E_oc",
    "E_gb": "E_gb",
    "E_hb": "E_hb",
    "E_rd": "E_rd",
    "E_sf": "E_sf",
    "E_tk": "E_tk",
    "E_ba": "E_ba",
    "E_bu": "E_bu",
    "Npc_ne": "npc_ne",
    "Npc_tkj": "npc_tk",
    "Ni": "ni",
}


def detect_studio_language():
    addon_dir = os.path.dirname(os.path.abspath(__file__))
    studio_cfg = os.path.join(os.path.dirname(addon_dir), "studio", "config.json")
    if os.path.exists(studio_cfg):
        try:
            with open(studio_cfg, "r", encoding="utf-8") as f:
                lang = json.load(f).get("Language", "").strip()
                if lang:
                    return lang
        except Exception:
            pass
    return "de"


def get_blender_locales_dir():
    addon_dir = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(os.path.dirname(addon_dir), "studio", "locales")


def get_available_addon_languages():
    loc_dir = get_blender_locales_dir()
    if os.path.exists(loc_dir):
        langs = sorted(d for d in os.listdir(loc_dir) if os.path.isdir(os.path.join(loc_dir, d)))
        if langs:
            return langs
    return ["de", "en"]


def tr(key, fallback="", scene=None):
    scn = scene or getattr(bpy.context, "scene", None)
    lang = getattr(scn, "d2m_language", "") if scn else ""
    if not lang:
        lang = detect_studio_language()

    if _D2M_LANG_CACHE["lang"] != lang:
        loc_dir = get_blender_locales_dir()
        data = {}
        for cand_lang in ("de", lang):
            fp = os.path.join(loc_dir, cand_lang, "blender_ui.json")
            if os.path.exists(fp):
                try:
                    with open(fp, "r", encoding="utf-8-sig") as f:
                        data.update(json.load(f))
                except Exception as exc:
                    print(f"[D2M] Konnte blender_ui.json nicht laden ({fp}): {exc}")
        _D2M_LANG_CACHE["lang"] = lang
        _D2M_LANG_CACHE["strings"] = data

    return _D2M_LANG_CACHE["strings"].get(key, fallback or key)


def tr_fmt(key, fallback="", scene=None, **kwargs):
    text = tr(key, fallback, scene=scene)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            pass
    return text

def get_addon_config_path():
    cfg_dir = bpy.utils.user_resource("CONFIG")
    os.makedirs(cfg_dir, exist_ok=True)
    return os.path.join(cfg_dir, "dusk2moon_addon_config.json")


def load_tool_paths():
    cfg_path = get_addon_config_path()
    paths = dict(DEFAULT_TOOL_PATHS)
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                paths.update(data)
        except Exception as exc:
            print(f"[D2M] Warnung beim Laden der Config: {exc}")
    return paths


def save_tool_paths(scene):
    cfg_path = get_addon_config_path()
    data = {
        "wszst": bpy.path.abspath(scene.d2m_wszst_path).strip(),
        "superbmd": bpy.path.abspath(scene.d2m_superbmd_path).strip(),
        "language": getattr(scene, "d2m_language", detect_studio_language()),
    }
    try:
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
    except Exception as exc:
        print(f"[D2M] Fehler beim Speichern der Config: {exc}")


def get_tool_path(tool_key):
    scn = getattr(bpy.context, "scene", None)
    prop_map = {
        "wszst": "d2m_wszst_path",
        "superbmd": "d2m_superbmd_path",
    }
    if scn and prop_map.get(tool_key) and hasattr(scn, prop_map[tool_key]):
        val = bpy.path.abspath(getattr(scn, prop_map[tool_key])).strip()
        if val:
            return val
    return load_tool_paths().get(tool_key, "")


def get_or_create_collection(name):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(col)
    return col


def nintendo_to_blender_pos(nx, ny, nz):
    return (nx, -nz, ny)


def blender_to_nintendo_pos(bx, by, bz):
    return (bx, bz, -by)


def nintendo_to_blender_rot(rx, ry, rz):
    rad_x = (rx / 32768.0) * math.pi
    rad_y = (-rz / 32768.0) * math.pi
    rad_z = (ry / 32768.0) * math.pi
    return Euler((rad_x, rad_y, rad_z), 'XYZ')


def blender_to_nintendo_rot(euler):
    rx = max(-32768, min(32767, int((euler.x / math.pi) * 32768.0)))
    ry = max(-32768, min(32767, int((euler.z / math.pi) * 32768.0)))
    rz = max(-32768, min(32767, int((-euler.y / math.pi) * 32768.0)))
    return (rx, ry, rz)


def find_file_recursive(root_dir, target_filename):
    for root, _, files in os.walk(root_dir):
        for f in files:
            if f.lower() == target_filename.lower():
                return os.path.join(root, f)
    return None


def resolve_unpacked_room_dir(src_path):
    if os.path.isdir(src_path):
        return src_path
    if os.path.isfile(src_path) and src_path.lower().endswith((".dzr", ".bmd", ".kcl")):
        parent = os.path.dirname(src_path)
        if os.path.basename(parent).lower() in ("dzr", "bmdr", "kcl", "plc"):
            return os.path.dirname(parent)
        return parent
    return ""


def detect_active_mod_dir():
    if "--" in sys.argv:
        extra = sys.argv[sys.argv.index("--") + 1:]
        if "--mod-dir" in extra:
            idx = extra.index("--mod-dir") + 1
            if idx < len(extra) and os.path.isdir(extra[idx]):
                return extra[idx]

    addon_dir = os.path.dirname(os.path.abspath(__file__))
    studio_cfg = os.path.join(os.path.dirname(addon_dir), "studio", "config.json")
    if os.path.exists(studio_cfg):
        try:
            with open(studio_cfg, "r", encoding="utf-8") as f:
                mod_dir = json.load(f).get("Mod", "").strip()
            if mod_dir and os.path.isdir(mod_dir):
                return mod_dir
        except Exception:
            pass
    return ""


def infer_stage_and_room(src_path):
    norm = os.path.normpath(src_path)
    parts = norm.split(os.sep)
    room_name, _ = os.path.splitext(os.path.basename(norm))
    stage_name = ""

    for i, part in enumerate(parts):
        if part.lower() == "stage" and i + 1 < len(parts):
            stage_name = parts[i + 1]
            if i + 2 < len(parts):
                room_name, _ = os.path.splitext(parts[i + 2])
            break

    if not stage_name and len(parts) >= 2:
        stage_name = parts[-2]
    return stage_name, room_name

def _import_dae_native_blender5(dae_path, target_collection):
    """Reiner Python-Collada-Importer für Blender 5.x (mit XML-Bereinigung & Diagnose)."""
    print(f"[D2M] Starte DAE-Import: {dae_path}")
    with open(dae_path, "r", encoding="utf-8", errors="ignore") as f:
        xml_text = f.read()

    # Ungültige & Zeichen in Materialnamen bereinigen, damit ET.fromstring nicht abstürzt
    xml_text = re.sub(r'&(?!amp;|lt;|gt;|quot;|apos;|#)', '&amp;', xml_text)
    root = ET.fromstring(xml_text)

    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.rsplit("}", 1)[-1]

    mat_id_to_name = {}
    for mat in root.findall(".//library_materials/material"):
        mid = mat.attrib.get("id", "")
        mname = mat.attrib.get("name") or mid.replace("-material", "")
        if mid:
            mat_id_to_name[mid] = mname

    geom_map = {}
    for geom in root.findall(".//library_geometries/geometry"):
        gid = geom.attrib.get("id", "")
        gname = geom.attrib.get("name") or gid
        mesh_el = geom.find("mesh")
        if mesh_el is None:
            continue

        sources = {}
        for src in mesh_el.findall("source"):
            sid = src.attrib.get("id", "")
            farr = src.find("float_array")
            acc = src.find("technique_common/accessor")
            if farr is not None and farr.text and acc is not None:
                stride = int(acc.attrib.get("stride", "3"))
                vals = [float(x) for x in farr.text.split()]
                sources[sid] = [tuple(vals[i:i + stride]) for i in range(0, len(vals), stride)]

        vert_pos_src = None
        verts_el = mesh_el.find("vertices")
        verts_id = verts_el.attrib.get("id", "") if verts_el is not None else ""
        if verts_el is not None:
            for inp in verts_el.findall("input"):
                if inp.attrib.get("semantic") == "POSITION":
                    vert_pos_src = inp.attrib.get("source", "").lstrip("#")

        geom_map[gid] = (gname, mesh_el, sources, verts_id, vert_pos_src)

    print(f"[D2M] Gefundene Geometrien in DAE: {len(geom_map)}")

    created_objs = []
    ordered_mats = []
    for imat in root.findall(".//instance_material"):
        tgt = imat.attrib.get("target", "").lstrip("#")
        raw_mname = mat_id_to_name.get(tgt, tgt)
        clean_mname = re.sub(r'^m\d+', '', raw_mname.replace("-material", ""))
        ordered_mats.append(clean_mname)

    if not ordered_mats:
        for mid, mname in mat_id_to_name.items():
            clean_mname = re.sub(r'^m\d+', '', mname.replace("-material", ""))
            ordered_mats.append(clean_mname)

    for gid, (gname, mesh_el, sources, verts_id, vert_pos_src) in geom_map.items():
        idx_m = re.search(r'meshId(\d+)', gid) or re.search(r'meshId(\d+)', gname)
        fallback_mat = ""
        if idx_m:
            m_idx = int(idx_m.group(1))
            if m_idx < len(ordered_mats):
                fallback_mat = ordered_mats[m_idx]

        obj_name = gname
        sym_to_mat = {"theresonlyone": fallback_mat} if fallback_mat else {}
        pos_list = sources.get(vert_pos_src, [])
        if not pos_list:
            continue



        b_mesh = bpy.data.meshes.new(gname)
        bm = bmesh.new()
        bm_verts = [bm.verts.new(nintendo_to_blender_pos(px, py, pz)) for px, py, pz in pos_list]
        bm.verts.ensure_lookup_table()
        uv_layer = bm.loops.layers.uv.new("UVMap")

        mat_slot_names = []
        for prim_tag in ("triangles", "polylist"):
            for prim in mesh_el.findall(prim_tag):
                mat_sym = prim.attrib.get("material", "")
                real_mat_name = sym_to_mat.get(mat_sym, mat_sym)
                if real_mat_name not in mat_slot_names:
                    mat_slot_names.append(real_mat_name)
                mat_idx = mat_slot_names.index(real_mat_name)

                inputs = prim.findall("input")
                verts_el = mesh_el.find("vertices")
                vert_inputs = verts_el.findall("input") if verts_el is not None else []

                max_off = max((int(inp.attrib.get("offset", "0")) for inp in inputs), default=0)
                stride = max_off + 1

                v_off = 0
                uv_off = None
                uv_src = None
                col_off = None
                col_src = None

                for inp in inputs:
                    sem = inp.attrib.get("semantic", "")
                    off = int(inp.attrib.get("offset", "0"))
                    src_id = inp.attrib.get("source", "").lstrip("#")
                    if sem == "VERTEX" or src_id == verts_id:
                        v_off = off
                    elif sem == "TEXCOORD" and uv_off is None:
                        uv_off = off
                        uv_src = src_id
                    elif sem == "COLOR" and col_off is None:
                        col_off = off
                        col_src = src_id

                # SuperBMD packt TEXCOORD & COLOR ins <vertices>-Element (Index = v_off)!
                for vinp in vert_inputs:
                    vsem = vinp.attrib.get("semantic", "")
                    vsrc = vinp.attrib.get("source", "").lstrip("#")
                    if vsem == "TEXCOORD" and uv_src is None:
                        uv_off = v_off
                        uv_src = vsrc
                    elif vsem == "COLOR" and col_src is None:
                        col_off = v_off
                        col_src = vsrc

                # Fallback über Source-Namen (-tex0 / -color0)
                if uv_src is None:
                    tex_key = next((k for k in sources if k.lower().endswith("-tex0") or "tex" in k.lower()), None)
                    if tex_key:
                        uv_off = v_off
                        uv_src = tex_key
                if col_src is None:
                    col_key = next((k for k in sources if k.lower().endswith("-color0") or "color" in k.lower()), None)
                    if col_key:
                        col_off = v_off
                        col_src = col_key

                p_el = prim.find("p")
                if p_el is None or not p_el.text:
                    continue
                indices = [int(x) for x in p_el.text.split()]
                uv_list = sources.get(uv_src, []) if uv_src else []
                col_list = sources.get(col_src, []) if col_src else []

                if prim_tag == "triangles":
                    tri_total = len(indices) // (3 * stride)
                    poly_counts = [3 for _ in range(tri_total)]
                else:
                    vc_el = prim.find("vcount")
                    poly_counts = [int(x) for x in vc_el.text.split()] if (vc_el is not None and vc_el.text) else []

                col_layer = bm.loops.layers.color.get("Col") or bm.loops.layers.color.new("Col")

                cursor = 0
                for vcount in poly_counts:
                    if cursor + vcount * stride > len(indices):
                        break
                    face_verts = []
                    face_uvs = []
                    face_cols = []
                    for k in range(vcount):
                        base = cursor + k * stride
                        vi = indices[base + v_off]
                        if 0 <= vi < len(bm_verts):
                            face_verts.append(bm_verts[vi])
                            if uv_off is not None and base + uv_off < len(indices):
                                uvi = indices[base + uv_off]
                                face_uvs.append(uv_list[uvi][:2] if 0 <= uvi < len(uv_list) else (0.0, 0.0))
                            else:
                                face_uvs.append((0.0, 0.0))
                            if col_off is not None and base + col_off < len(indices):
                                ci = indices[base + col_off]
                                if 0 <= ci < len(col_list):
                                    c_val = col_list[ci]
                                    rgba = tuple(c_val[:4]) if len(c_val) >= 4 else (c_val[0], c_val[1], c_val[2], 1.0)
                                    face_cols.append(rgba)
                                else:
                                    face_cols.append((1.0, 1.0, 1.0, 1.0))
                            else:
                                face_cols.append((1.0, 1.0, 1.0, 1.0))
                    cursor += vcount * stride

                    if len(face_verts) >= 3 and len(set(face_verts)) == len(face_verts):
                        try:
                            face = bm.faces.new(face_verts)
                            face.material_index = mat_idx
                            for loop, uv, rgba in zip(face.loops, face_uvs, face_cols):
                                loop[uv_layer].uv = uv
                                loop[col_layer] = rgba
                        except ValueError:
                            pass

        bm.to_mesh(b_mesh)
        bm.free()

        for mname in mat_slot_names:
            b_mat = bpy.data.materials.get(mname) or bpy.data.materials.new(name=mname or "D2M_Mat")
            b_mesh.materials.append(b_mat)

        b_obj = bpy.data.objects.new(obj_name or gname, b_mesh)
        target_collection.objects.link(b_obj)
        created_objs.append(b_obj)

    print(f"[D2M] DAE nativ importiert: {len(created_objs)} Meshes aus {dae_path}")
    return created_objs

    """Reiner Python-Collada-Importer für Blender 5.x (ohne Namespace-Abhängigkeit)."""
    tree = ET.parse(dae_path)
    root = tree.getroot()

    # Namespaces komplett entfernen, damit findall() immer greift
    for el in root.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)

    mat_id_to_name = {}
    for mat in root.findall(".//library_materials/material"):
        mid = mat.attrib.get("id", "")
        mname = mat.attrib.get("name") or mid.replace("-material", "")
        if mid:
            mat_id_to_name[mid] = mname

    geom_map = {}
    for geom in root.findall(".//library_geometries/geometry"):
        gid = geom.attrib.get("id", "")
        gname = geom.attrib.get("name") or gid
        mesh_el = geom.find("mesh")
        if mesh_el is None:
            continue

        sources = {}
        for src in mesh_el.findall("source"):
            sid = src.attrib.get("id", "")
            farr = src.find("float_array")
            acc = src.find("technique_common/accessor")
            if farr is not None and farr.text and acc is not None:
                stride = int(acc.attrib.get("stride", "3"))
                vals = [float(x) for x in farr.text.split()]
                sources[sid] = [tuple(vals[i:i + stride]) for i in range(0, len(vals), stride)]

        vert_pos_src = None
        verts_el = mesh_el.find("vertices")
        verts_id = verts_el.attrib.get("id", "") if verts_el is not None else ""
        if verts_el is not None:
            for inp in verts_el.findall("input"):
                if inp.attrib.get("semantic") == "POSITION":
                    vert_pos_src = inp.attrib.get("source", "").lstrip("#")

        geom_map[gid] = (gname, mesh_el, sources, verts_id, vert_pos_src)

    created_objs = []
    inst_entries = []
    for node in root.findall(".//library_visual_scenes/visual_scene//node"):
        for inst in list(node.findall("instance_geometry")) + list(node.findall("instance_controller")):
            url = inst.attrib.get("url", "").lstrip("#").replace("-skin", "")
            sym_to_mat = {}
            for imat in inst.findall(".//instance_material"):
                sym = imat.attrib.get("symbol", "")
                tgt = imat.attrib.get("target", "").lstrip("#")
                sym_to_mat[sym] = mat_id_to_name.get(tgt, tgt.replace("-material", ""))
            inst_entries.append((node.attrib.get("name") or url, url, sym_to_mat))

    if not inst_entries:
        for gid, (gname, _, _, _, _) in geom_map.items():
            inst_entries.append((gname, gid, {}))

    for obj_name, gid, sym_to_mat in inst_entries:
        if gid not in geom_map:
            continue
        gname, mesh_el, sources, verts_id, vert_pos_src = geom_map[gid]
        pos_list = sources.get(vert_pos_src, [])
        if not pos_list:
            continue

        b_mesh = bpy.data.meshes.new(gname)
        bm = bmesh.new()
        bm_verts = [bm.verts.new(nintendo_to_blender_pos(px, py, pz)) for px, py, pz in pos_list]
        bm.verts.ensure_lookup_table()
        uv_layer = bm.loops.layers.uv.new("UVMap")

        mat_slot_names = []
        for prim_tag in ("triangles", "polylist"):
            for prim in mesh_el.findall(prim_tag):
                mat_sym = prim.attrib.get("material", "")
                real_mat_name = sym_to_mat.get(mat_sym, mat_sym)
                if real_mat_name not in mat_slot_names:
                    mat_slot_names.append(real_mat_name)
                mat_idx = mat_slot_names.index(real_mat_name)

                inputs = prim.findall("input")
                max_off = max((int(inp.attrib.get("offset", "0")) for inp in inputs), default=0)
                stride = max_off + 1

                v_off = 0
                uv_off = None
                uv_src = None
                for inp in inputs:
                    sem = inp.attrib.get("semantic", "")
                    off = int(inp.attrib.get("offset", "0"))
                    src_id = inp.attrib.get("source", "").lstrip("#")
                    if sem == "VERTEX" or src_id == verts_id:
                        v_off = off
                    elif sem == "TEXCOORD" and uv_off is None:
                        uv_off = off
                        uv_src = src_id

                p_el = prim.find("p")
                if p_el is None or not p_el.text:
                    continue
                indices = [int(x) for x in p_el.text.split()]
                uv_list = sources.get(uv_src, []) if uv_src else []

                if prim_tag == "triangles":
                    tri_total = len(indices) // (3 * stride)
                    poly_counts = [3 for _ in range(tri_total)]
                else:
                    vc_el = prim.find("vcount")
                    poly_counts = [int(x) for x in vc_el.text.split()] if (vc_el is not None and vc_el.text) else []

                cursor = 0
                for vcount in poly_counts:
                    if cursor + vcount * stride > len(indices):
                        break
                    face_verts = []
                    face_uvs = []
                    for k in range(vcount):
                        base = cursor + k * stride
                        vi = indices[base + v_off]
                        if 0 <= vi < len(bm_verts):
                            face_verts.append(bm_verts[vi])
                            if uv_off is not None and base + uv_off < len(indices):
                                uvi = indices[base + uv_off]
                                face_uvs.append(uv_list[uvi][:2] if 0 <= uvi < len(uv_list) else (0.0, 0.0))
                            else:
                                face_uvs.append((0.0, 0.0))
                    cursor += vcount * stride

                    if len(face_verts) >= 3 and len(set(face_verts)) == len(face_verts):
                        try:
                            face = bm.faces.new(face_verts)
                            face.material_index = mat_idx
                            for loop, uv in zip(face.loops, face_uvs):
                                loop[uv_layer].uv = uv
                        except ValueError:
                            pass

        bm.to_mesh(b_mesh)
        bm.free()

        for mname in mat_slot_names:
            b_mat = bpy.data.materials.get(mname) or bpy.data.materials.new(name=mname or "D2M_Mat")
            b_mesh.materials.append(b_mat)

        b_obj = bpy.data.objects.new(obj_name or gname, b_mesh)
        target_collection.objects.link(b_obj)
        created_objs.append(b_obj)

    print(f"[D2M] DAE nativ importiert: {len(created_objs)} Meshes aus {dae_path}")
    return created_objs

    """Reiner Python-Collada-Importer für Blender 5.x (ohne wm.collada_import)."""
    tree = ET.parse(dae_path)
    root = tree.getroot()
    ns = {"c": "http://collada.org"}

    mat_id_to_name = {}
    for mat in root.findall(".//c:library_materials/c:material", ns):
        mid = mat.attrib.get("id", "")
        mname = mat.attrib.get("name") or mid.replace("-material", "")
        if mid:
            mat_id_to_name[mid] = mname

    geom_map = {}
    for geom in root.findall(".//c:library_geometries/c:geometry", ns):
        gid = geom.attrib.get("id", "")
        gname = geom.attrib.get("name") or gid
        mesh_el = geom.find("c:mesh", ns)
        if mesh_el is None:
            continue

        sources = {}
        for src in mesh_el.findall("source"):
            sid = src.attrib.get("id", "")
            farr = src.find("float_array")
            acc = src.find("technique_common/accessor")
            if farr is not None and farr.text and acc is not None:
                params = acc.findall("param")
                stride = int(acc.attrib.get("stride", str(len(params) if params else 3)))
                vals = [float(x) for x in farr.text.split()]
                sources[sid] = [tuple(vals[i:i + stride]) for i in range(0, len(vals), stride)]


        vert_pos_src = None
        verts_el = mesh_el.find("c:vertices", ns)
        verts_id = verts_el.attrib.get("id", "") if verts_el is not None else ""
        if verts_el is not None:
            for inp in verts_el.findall("c:input", ns):
                if inp.attrib.get("semantic") == "POSITION":
                    vert_pos_src = inp.attrib.get("source", "").lstrip("#")

        geom_map[gid] = (gname, mesh_el, sources, verts_id, vert_pos_src)

    created_objs = []
    nodes = root.findall(".//c:library_visual_scenes/c:visual_scene//c:node", ns)
    inst_entries = []
    for node in nodes:
        for inst in list(node.findall("c:instance_geometry", ns)) + list(node.findall("c:instance_controller", ns)):
            url = inst.attrib.get("url", "").lstrip("#").replace("-skin", "")
            sym_to_mat = {}
            for imat in inst.findall(".//c:instance_material", ns):
                sym = imat.attrib.get("symbol", "")
                tgt = imat.attrib.get("target", "").lstrip("#")
                sym_to_mat[sym] = mat_id_to_name.get(tgt, tgt.replace("-material", ""))
            inst_entries.append((node.attrib.get("name") or url, url, sym_to_mat))

    if not inst_entries:
        for gid, (gname, _, _, _, _) in geom_map.items():
            inst_entries.append((gname, gid, {}))

    for obj_name, gid, sym_to_mat in inst_entries:
        if gid not in geom_map:
            continue
        gname, mesh_el, sources, verts_id, vert_pos_src = geom_map[gid]
        pos_list = sources.get(vert_pos_src, [])
        if not pos_list:
            continue

        b_mesh = bpy.data.meshes.new(gname)
        bm = bmesh.new()
        bm_verts = [bm.verts.new((p[0], -p[2], p[1])) for p in pos_list]
        bm.verts.ensure_lookup_table()
        uv_layer = bm.loops.layers.uv.new("UVMap")

        mat_slot_names = []
        for prim_tag in ("c:triangles", "c:polylist"):
            for prim in mesh_el.findall(prim_tag, ns):
                mat_sym = prim.attrib.get("material", "")
                real_mat_name = sym_to_mat.get(mat_sym, mat_sym)
                if real_mat_name not in mat_slot_names:
                    mat_slot_names.append(real_mat_name)
                mat_idx = mat_slot_names.index(real_mat_name)

                inputs = prim.findall("c:input", ns)
                max_off = max((int(inp.attrib.get("offset", "0")) for inp in inputs), default=0)
                stride = max_off + 1

                v_off = 0
                uv_off = None
                uv_src = None
                for inp in inputs:
                    sem = inp.attrib.get("semantic", "")
                    off = int(inp.attrib.get("offset", "0"))
                    src_id = inp.attrib.get("source", "").lstrip("#")
                    if sem == "VERTEX" or src_id == verts_id:
                        v_off = off
                    elif sem == "TEXCOORD" and uv_off is None:
                        uv_off = off
                        uv_src = src_id

                p_el = prim.find("c:p", ns)
                if p_el is None or not p_el.text:
                    continue
                indices = [int(x) for x in p_el.text.split()]
                uv_list = sources.get(uv_src, []) if uv_src else []

                if prim_tag == "c:triangles":
                    poly_counts = [3] * (len(indices) // (3 * stride))
                else:
                    vc_el = prim.find("c:vcount", ns)
                    poly_counts = [int(x) for x in vc_el.text.split()] if (vc_el is not None and vc_el.text) else []

                cursor = 0
                for vcount in poly_counts:
                    if cursor + vcount * stride > len(indices):
                        break
                    face_verts = []
                    face_uvs = []
                    for k in range(vcount):
                        base = cursor + k * stride
                        vi = indices[base + v_off]
                        if 0 <= vi < len(bm_verts):
                            face_verts.append(bm_verts[vi])
                            if uv_off is not None and base + uv_off < len(indices):
                                uvi = indices[base + uv_off]
                                face_uvs.append(uv_list[uvi][:2] if 0 <= uvi < len(uv_list) else (0.0, 0.0))
                            else:
                                face_uvs.append((0.0, 0.0))
                    cursor += vcount * stride

                    if len(face_verts) >= 3 and len(set(face_verts)) == len(face_verts):
                        try:
                            face = bm.faces.new(face_verts)
                            face.material_index = mat_idx
                            for loop, uv in zip(face.loops, face_uvs):
                                loop[uv_layer].uv = uv
                        except ValueError:
                            pass

        bm.to_mesh(b_mesh)
        bm.free()

        for mname in mat_slot_names:
            b_mat = bpy.data.materials.get(mname) or bpy.data.materials.new(name=mname or "D2M_Mat")
            b_mesh.materials.append(b_mat)

        b_obj = bpy.data.objects.new(obj_name or gname, b_mesh)
        target_collection.objects.link(b_obj)
        created_objs.append(b_obj)

    print(f"[D2M] DAE nativ importiert: {len(created_objs)} Meshes aus {dae_path}")
    return created_objs

def import_dzr(dzr_path):
    if not dzr_path or not os.path.exists(dzr_path):
        return
    with open(dzr_path, "rb") as f:
        data = f.read()

    bpy.context.scene["d2m_raw_dzr"] = data.hex()
    if len(data) < 4:
        return

    chunk_count, = struct.unpack(">I", data[0:4])
    col_dzr = get_or_create_collection("DZR_Actors")
    bpy.context.scene.d2m_scls_items.clear()
    bpy.context.scene.d2m_scls_index = 0

    toc_entries = []
    for i in range(chunk_count):
        toc_off = 4 + i * 12
        if toc_off + 12 > len(data):
            break
        tag = data[toc_off:toc_off + 4].decode("ascii", errors="ignore")
        count, offset = struct.unpack(">II", data[toc_off + 4:toc_off + 12])
        toc_entries.append((tag, count, offset))

    for tag, count, offset in toc_entries:
        if count == 0:
            continue

        if tag == "SCLS":
            for j in range(count):
                entry_off = offset + j * 12
                if entry_off + 12 > len(data):
                    break
                stg_raw, sp_id, rm_no, fd_tp, pad_b = struct.unpack(">8sBBBB", data[entry_off:entry_off + 12])
                stg_str = stg_raw.partition(b"\x00")[0].decode("ascii", errors="ignore")
                it = bpy.context.scene.d2m_scls_items.add()
                it["stage_name"] = stg_str
                it["spawn_id"] = sp_id
                it["room_no"] = rm_no
                it["fade_type"] = fd_tp
                it["pad_byte"] = pad_b
                it["entry_index"] = j
                it["modified"] = False

        elif tag in ("ACTR", "PLYR", "TRES", "TGOB") or tag.startswith(("ACT", "TRE")):
            for j in range(count):
                entry_off = offset + j * 32
                if entry_off + 32 > len(data):
                    break
                name_bytes, params, x, y, z, rx, ry, rz, enemy_id = struct.unpack(
                    ">8sIfffhhhH", data[entry_off:entry_off + 32]
                )
                actor_name = name_bytes.partition(b"\x00")[0].decode("ascii", errors="ignore")

                empty = bpy.data.objects.new(f"[{tag}] {actor_name}", None)
                empty.empty_display_type = 'SINGLE_ARROW'
                empty.empty_display_size = 80.0
                empty.location = nintendo_to_blender_pos(x, y, z)
                empty.rotation_euler = nintendo_to_blender_rot(rx, ry, rz)

                empty["tp_tag"] = tag
                empty["tp_stride"] = 32
                empty["tp_name"] = actor_name
                empty["tp_params"] = f"0x{params:08X}"
                empty["tp_enemy_id"] = enemy_id
                col_dzr.objects.link(empty)

        elif tag in ("SCOB", "TGSB", "AROB", "TGDR") or tag.startswith("SCO"):
            for j in range(count):
                entry_off = offset + j * 36
                if entry_off + 36 > len(data):
                    break
                name_bytes, params, x, y, z, rx, ry, rz, enemy_id, sx, sy, sz, pad = struct.unpack(
                    ">8sIfffhhhHBBBB", data[entry_off:entry_off + 36]
                )
                actor_name = name_bytes.partition(b"\x00")[0].decode("ascii", errors="ignore")

                empty = bpy.data.objects.new(f"[{tag}] {actor_name}", None)
                empty.empty_display_type = 'CUBE'
                empty.empty_display_size = 5.0
                empty.location = nintendo_to_blender_pos(x, y, z)
                empty.rotation_euler = nintendo_to_blender_rot(rx, ry, rz)
                empty.scale = (max(0.1, float(sx)), max(0.1, float(sz)), max(0.1, float(sy)))

                empty["tp_tag"] = tag
                empty["tp_stride"] = 36
                empty["tp_name"] = actor_name
                empty["tp_params"] = f"0x{params:08X}"
                empty["tp_enemy_id"] = enemy_id
                empty["tp_pad"] = pad
                col_dzr.objects.link(empty)

                
def export_dzr(dzr_path):
    raw_hex = bpy.context.scene.get("d2m_raw_dzr", "")
    grouped = {}

    col_dzr = bpy.data.collections.get("DZR_Actors")
    if col_dzr:
        for obj in col_dzr.objects:
            tag = obj.get("tp_tag", "ACTR")
            is_36 = tag in ("SCOB", "TGSB", "AROB", "TGDR") or tag.startswith("SCO")
            stride = int(obj.get("tp_stride", 36 if is_36 else 32))
            grouped.setdefault(tag, [])

            name_bytes = str(obj.get("tp_name", "E_oc"))[:8].encode("ascii", errors="ignore").ljust(8, b"\x00")
            param_str = str(obj.get("tp_params", "0xFFFFFF00"))
            params = int(param_str, 16) if param_str.startswith("0x") else int(param_str)

            x, y, z = blender_to_nintendo_pos(*obj.location)
            rx, ry, rz = blender_to_nintendo_rot(obj.rotation_euler)
            enemy_id = int(obj.get("tp_enemy_id", 0xFFFF))

            if stride == 36:
                sx = max(0, min(255, int(round(obj.scale.x))))
                sy = max(0, min(255, int(round(obj.scale.z))))
                sz = max(0, min(255, int(round(obj.scale.y))))
                pad = int(obj.get("tp_pad", 0xFF))
                packed = struct.pack(">8sIfffhhhHBBBB", name_bytes, params, x, y, z, rx, ry, rz, enemy_id, sx, sy, sz, pad)
            else:
                packed = struct.pack(">8sIfffhhhH", name_bytes, params, x, y, z, rx, ry, rz, enemy_id)
            grouped[tag].append(packed)

    chunks = []
    raw_payloads = {}
    if raw_hex:
        orig_data = bytes.fromhex(raw_hex)
        orig_count, = struct.unpack(">I", orig_data[0:4])

        orig_toc = []
        for i in range(orig_count):
            toc_off = 4 + i * 12
            tag = orig_data[toc_off:toc_off + 4].decode("ascii", errors="ignore")
            c_num, c_off = struct.unpack(">II", orig_data[toc_off + 4:toc_off + 12])
            orig_toc.append({"tag": tag, "count": c_num, "offset": c_off})

        all_offsets = sorted({x["offset"] for x in orig_toc if x["count"] > 0 and x["offset"] > 0})
        for item in orig_toc:
            if item["count"] == 0:
                raw_payloads[item["tag"]] = b""
            else:
                bigger = [o for o in all_offsets if o > item["offset"]]
                end_off = min(bigger) if bigger else len(orig_data)
                raw_payloads[item["tag"]] = orig_data[item["offset"]:end_off]

        for item in orig_toc:
            tag = item["tag"]
            if tag in grouped:
                if grouped[tag]:
                    chunks.append((tag, len(grouped[tag]), b"".join(grouped[tag])))
                grouped[tag] = []
            else:
                chunks.append((tag, item["count"], raw_payloads[tag]))

    for tag, entries in grouped.items():
        if entries:
            chunks.append((tag, len(entries), b"".join(entries)))

    needed_archives = set()
    if col_dzr:
        for obj in col_dzr.objects:
            aname = str(obj.get("tp_name", "")).strip()
            if aname in ACTOR_TO_ARCHIVE:
                needed_archives.add(ACTOR_TO_ARCHIVE[aname][:8])

    if needed_archives:
        obja_idx = next((idx for idx, (t, _, _) in enumerate(chunks) if t in ("OBJA", "OBJG")), None)
        if obja_idx is not None:
            tag, cnt, pay = chunks[obja_idx]
            pay_ba = bytearray(pay)
            existing = {pay_ba[i * 8:(i + 1) * 8].partition(b"\x00")[0].decode("ascii", errors="ignore").lower() for i in range(cnt)}
            for arch in sorted(needed_archives):
                if arch.lower() not in existing:
                    pay_ba += arch.encode("ascii")[:8].ljust(8, b"\x00")
                    cnt += 1
            chunks[obja_idx] = (tag, cnt, bytes(pay_ba))
        else:
            pay_ba = b"".join(arch.encode("ascii")[:8].ljust(8, b"\x00") for arch in sorted(needed_archives))
            chunks.append(("OBJA", len(needed_archives), pay_ba))

    scls_items = bpy.context.scene.d2m_scls_items
    if len(scls_items) > 0:
        scls_ba = bytearray()
        for it in scls_items:
            stg_bytes = it.stage_name.encode("ascii", errors="ignore")[:8].ljust(8, b"\x00")
            scls_ba += struct.pack(
                ">8sBBBB",
                stg_bytes,
                it.spawn_id & 0xFF,
                it.room_no & 0xFF,
                it.fade_type & 0xFF,
                it.pad_byte & 0xFF,
            )
        scls_idx = next((idx for idx, (t, _, _) in enumerate(chunks) if t == "SCLS"), None)
        if scls_idx is not None:
            chunks[scls_idx] = ("SCLS", len(scls_items), bytes(scls_ba))
        else:
            chunks.append(("SCLS", len(scls_items), bytes(scls_ba)))

    if raw_hex and raw_payloads.get("PLYR"):
        plyr_ba = bytearray(raw_payloads["PLYR"])
        plyr_objs = [o for o in col_dzr.objects if o.get("tp_tag") == "PLYR"] if col_dzr else []
        for idx_p, pobj in enumerate(plyr_objs):
            off_p = idx_p * 32
            if off_p + 32 <= len(plyr_ba):
                tx, ty, tz = pobj.location.x, pobj.location.z, -pobj.location.y
                ry = int((math.degrees(pobj.rotation_euler.z) % 360.0) / 360.0 * 65536.0) & 0xFFFF
                struct.pack_into(">fff", plyr_ba, off_p + 12, tx, ty, tz)
                struct.pack_into(">H", plyr_ba, off_p + 26, ry)
        plyr_idx = next((idx for idx, (t, _, _) in enumerate(chunks) if t == "PLYR"), None)
        if plyr_idx is not None:
            chunks[plyr_idx] = ("PLYR", len(plyr_ba) // 32, bytes(plyr_ba))

    header = struct.pack(">I", len(chunks))
    toc = bytearray()
    body = bytearray()
    toc_size = 4 + len(chunks) * 12

    for tag, count, payload in chunks:
        while len(body) % 4 != 0:
            body.append(0xFF)
        current_offset = toc_size + len(body)
        toc.extend(struct.pack(">4sII", tag.encode("ascii"), count, current_offset))
        body.extend(payload)

    with open(dzr_path, "wb") as f:
        f.write(header + toc + body)

def append_solid_plc_entry(orig_plc_path, out_plc_path, surface_type="WOOD"):
    if not orig_plc_path or not os.path.exists(orig_plc_path):
        return 0x0002
    with open(orig_plc_path, "rb") as f:
        plc_data = bytearray(f.read())
    if len(plc_data) < 0x18:
        os.makedirs(os.path.dirname(out_plc_path), exist_ok=True)
        shutil.copy2(orig_plc_path, out_plc_path)
        return 0x0002

    header_size = 0x10 if len(plc_data) >= 0x24 and (len(plc_data) - 0x10) % 20 == 0 else 0x08
    # TP PLC Header: Magic "PLC " (4B), EntrySize (2B = 0x0014), Count (2B) -> insgesamt 8 Bytes Header!
    entry_size, orig_count = struct.unpack(">HH", plc_data[4:8])
    if entry_size != 20 or 8 + orig_count * 20 > len(plc_data):
        header_size = 0x10
        entry_size = 20
        orig_count = (len(plc_data) - header_size) // entry_size
    else:
        header_size = 8

    # Sauberen Nicht-Exit-Eintrag (Exit-Byte 0xFF) als Basis kopieren
    base_entry = bytearray(plc_data[header_size : header_size + entry_size])
    for i in range(orig_count):
        off = header_size + i * entry_size
        ent = plc_data[off : off + entry_size]
        if ent[2] == 0xFF or ent[6] == 0xFF:
            base_entry = bytearray(ent)
            break

    surf_map = {"DEFAULT": 0, "WOOD": 1, "STONE": 2, "METAL": 3, "ICE": 4}
    if surface_type in surf_map:
        base_entry[0] = surf_map[surface_type]

    new_idx = orig_count
    # Direkt hinter dem letzten echten Eintrag einfügen (vor eventuellem Alignment-Padding)
    insert_pos = header_size + orig_count * entry_size
    plc_data = plc_data[:insert_pos] + base_entry

    if header_size == 8:
        struct.pack_into(">H", plc_data, 6, orig_count + 1)
    else:
        struct.pack_into(">I", plc_data, 0x08, orig_count + 1)


    os.makedirs(os.path.dirname(out_plc_path), exist_ok=True)
    with open(out_plc_path, "wb") as f:
        f.write(plc_data)

    print(f"[D2M PLC] Neuer Solid-Eintrag #{new_idx} ({surface_type}) in room.plc geschrieben!", flush=True)
    return new_idx

def export_kcl_from_collection(kcl_filepath, orig_kcl_path=None):
    col_kcl = bpy.data.collections.get("Collision_Mesh")
    if not col_kcl:
        return False

    new_kcl_objs = [o for o in col_kcl.objects if o.type == 'MESH' and o.name != "Room_Collision"]
    if not new_kcl_objs:
        if orig_kcl_path and os.path.exists(orig_kcl_path):
            shutil.copy2(orig_kcl_path, kcl_filepath)
            return True
        return False

    if not orig_kcl_path or not os.path.exists(orig_kcl_path):
        return False

    with open(orig_kcl_path, "rb") as f:
        orig_data = bytearray(f.read())

    if len(orig_data) < 0x38:
        return False

    pos_off, nrm_off, prism_off, octree_off = struct.unpack(">IIII", orig_data[0:16])
    version_val, = struct.unpack(">I", orig_data[0x10:0x14])
    min_x, min_y, min_z = struct.unpack(">fff", orig_data[0x14:0x20])
    x_mask, y_mask, z_mask = struct.unpack(">III", orig_data[0x20:0x2C])
    x_shift, y_shift, z_shift = struct.unpack(">III", orig_data[0x2C:0x38])

    real_prism_start = prism_off + 0x10
    pos_bytes = bytearray(orig_data[pos_off:nrm_off])
    nrm_bytes = bytearray(orig_data[nrm_off:real_prism_start])
    prism_bytes = bytearray(orig_data[real_prism_start:octree_off])
    octree_bytes = bytearray(orig_data[octree_off:])

    while len(pos_bytes) % 12 != 0:
        pos_bytes.append(0)
    while len(nrm_bytes) % 12 != 0:
        nrm_bytes.append(0)
    while len(prism_bytes) % 16 != 0:
        prism_bytes.append(0)

    default_flag = 0x0002
    new_prism_indices = []
    depsgraph = bpy.context.evaluated_depsgraph_get()

    for obj in new_kcl_objs:
        if not obj.data or len(obj.data.polygons) == 0:
            continue
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.transform(obj.matrix_world)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()

        for face in bm.faces:
            if len(face.verts) != 3:
                continue
            v0_b, v1_b, v2_b = [v.co for v in face.verts]
            v0 = Vector((v0_b.x, v0_b.z, -v0_b.y))
            v1 = Vector((v1_b.x, v1_b.z, -v1_b.y))
            v2 = Vector((v2_b.x, v2_b.z, -v2_b.y))

            fn = (v1 - v0).cross(v2 - v0)
            if fn.length < 1e-6:
                continue
            fn.normalize()

            na = (v1 - v0).cross(fn)
            if na.length < 1e-6:
                continue
            na.normalize()
            if na.dot(v2 - v0) > 0:
                na = -na

            nb = fn.cross(v2 - v0)
            if nb.length < 1e-6:
                continue
            nb.normalize()
            if nb.dot(v1 - v0) > 0:
                nb = -nb

            nc = (v2 - v1).cross(fn)
            if nc.length < 1e-6:
                continue
            nc.normalize()
            if nc.dot(v1 - v0) < 0:
                nc = -nc

            length = (v1 - v0).dot(nc)
            if length <= 1e-4:
                continue

            p_idx = len(pos_bytes) // 12
            pos_bytes += struct.pack(">fff", v0.x, v0.y, v0.z)

            base_n = len(nrm_bytes) // 12
            nrm_bytes += struct.pack(">fff", fn.x, fn.y, fn.z)
            nrm_bytes += struct.pack(">fff", na.x, na.y, na.z)
            nrm_bytes += struct.pack(">fff", nb.x, nb.y, nb.z)
            nrm_bytes += struct.pack(">fff", nc.x, nc.y, nc.z)

            new_p_idx = (len(prism_bytes) // 16) + 1
            prism_bytes += struct.pack(">fHHHHHH", length, p_idx, base_n, base_n + 1, base_n + 2, base_n + 3, default_flag)
            new_prism_indices.append(new_p_idx)

        bm.free()

    if new_prism_indices and len(octree_bytes) >= 4:
        # 8 Ecken + Zentrum der neuen Kollisions-Meshes im GameCube-KCL-Raum sammeln
        sample_pts = []
        for obj in new_kcl_objs:
            corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
            gc_corners = [Vector((p.x, p.z, -p.y)) for p in corners]
            center = sum(gc_corners, Vector((0, 0, 0))) / len(gc_corners)
            sample_pts.extend(gc_corners)
            sample_pts.append(center)

        # Exakte zelda/tp dBgS_Octree Traversierung (ohne fehlerhaften x_mask-Abbruch!)
        cell_size = float(1 << x_shift)
        nx = max(1, (((~x_mask) & 0xFFFFFFFF) + 1) >> x_shift)
        ny = max(1, (((~y_mask) & 0xFFFFFFFF) + 1) >> x_shift)
        nz = max(1, (((~z_mask) & 0xFFFFFFFF) + 1) >> x_shift)
        root_count = nx * ny * nz

        target_ptr_offsets = set()
        for pt in sample_pts:
            ix = max(0, min(nx - 1, int((pt.x - min_x) // cell_size)))
            iy = max(0, min(ny - 1, int((pt.y - min_y) // cell_size)))
            iz = max(0, min(nz - 1, int((pt.z - min_z) // cell_size)))
            root_idx = (iz * ny + iy) * nx + ix

            if root_idx >= root_count:
                continue

            ptr_off = root_idx * 4
            cur_shift = x_shift
            dx = int(pt.x - min_x)
            dy = int(pt.y - min_y)
            dz = int(pt.z - min_z)

            for _ in range(16):
                if ptr_off + 4 > len(octree_bytes):
                    break
                val, = struct.unpack(">I", octree_bytes[ptr_off : ptr_off + 4])
                if val == 0:
                    break
                if (val & 0x80000000) != 0:
                    target_ptr_offsets.add(ptr_off)
                    break
                cur_shift -= 1
                if cur_shift < 0:
                    break
                sub_idx = ((dx >> cur_shift) & 1) | (((dy >> cur_shift) & 1) << 1) | (((dz >> cur_shift) & 1) << 2)
                block_base = 0 if ptr_off < root_count * 4 else (ptr_off & ~0x1F)
                ptr_off = block_base + (val & 0x7FFFFFFF) + sub_idx * 4


        octree_mut = bytearray(octree_bytes)
        new_extra = b"".join(struct.pack(">H", idx) for idx in new_prism_indices)
        leaf_cache = {}
        updated = 0

        for ptr_off in sorted(target_ptr_offsets):
            block_base = 0 if ptr_off < root_count * 4 else (ptr_off & ~0x1F)
            val, = struct.unpack(">I", octree_mut[ptr_off : ptr_off + 4])
            old_leaf_off = block_base + (val & 0x7FFFFFFF)
            if old_leaf_off not in leaf_cache:
                tri_list = bytearray()
                p = old_leaf_off
                while p + 2 <= len(octree_bytes):
                    t_id, = struct.unpack(">H", octree_bytes[p : p + 2])
                    p += 2
                    if t_id == 0x0000:
                        break
                    tri_list += struct.pack(">H", t_id)
                new_leaf_off = len(octree_mut)
                octree_mut += tri_list + new_extra + b"\x00\x00"
                leaf_cache[old_leaf_off] = new_leaf_off

            new_rel = leaf_cache[old_leaf_off] - block_base
            struct.pack_into(">I", octree_mut, ptr_off, 0x80000000 | new_rel)
            updated += 1

        print(f"[D2M KCL] {len(new_prism_indices)} Dreiecke sauber in {updated} exakte TP-Octree-Zellen eingehängt!", flush=True)
        octree_bytes = octree_mut

    while len(octree_bytes) % 32 != 0:
        octree_bytes.append(0)


    new_pos_off = 0x38
    new_nrm_off = new_pos_off + len(pos_bytes)
    new_prism_off = (new_nrm_off + len(nrm_bytes)) - 0x10
    new_octree_off = (new_prism_off + 0x10) + len(prism_bytes)

    new_header = struct.pack(
        ">IIIIIfffIIIIII",
        new_pos_off, new_nrm_off, new_prism_off, new_octree_off,
        version_val,
        min_x, min_y, min_z,
        x_mask, y_mask, z_mask,
        x_shift, y_shift, z_shift
    )

    with open(kcl_filepath, "wb") as kf:
        kf.write(new_header)
        kf.write(pos_bytes)
        kf.write(nrm_bytes)
        kf.write(prism_bytes)
        kf.write(octree_bytes)

    return True


def _mark_scls_modified(self, context):
    self["modified"] = True


class D2M_OT_InstallDependencies(bpy.types.Operator):
    bl_idname = "d2m.install_dependencies"
    bl_label = "gclib automatisch installieren"
    bl_description = "Installiert LagoLunatics gclib direkt in Blenders Python-Umgebung"

    def execute(self, context):
        try:
            subprocess.run(
                [sys.executable, "-m", "pip", "install", "--upgrade", "gclib @ git+https://github.com"],
                check=True
            )
            self.report({'INFO'}, tr("msg_deps_ok", "gclib erfolgreich installiert!", scene=context.scene))
            return {'FINISHED'}
        except Exception as exc:
            self.report({'ERROR'}, tr_fmt("msg_deps_err", "Pip-Fehler: {err}", scene=context.scene, err=exc))
            return {'CANCELLED'}


class D2M_SCLS_Item(bpy.types.PropertyGroup):
    stage_name: bpy.props.StringProperty(
        name="Ziel-Stage",
        description="8-stelliger Stage-Code (z. B. R_SP01, F_SP103, F_SP108)",
        maxlen=8,
        default="F_SP103",
        update=_mark_scls_modified
    )
    spawn_id: bpy.props.IntProperty(
        name="Spawn-ID",
        description="PLYR-Spawnpunkt im Zielraum (0..255)",
        min=0, max=255,
        default=0,
        update=_mark_scls_modified
    )
    room_no: bpy.props.IntProperty(
        name="Ziel-Raum",
        description="Raumnummer in der Ziel-Stage (z. B. 0 für R00_00, 1 für R01_00)",
        min=0, max=255,
        default=0,
        update=_mark_scls_modified
    )
    fade_type: bpy.props.IntProperty(
        name="Fade-Typ",
        description="Übergangs-Animation / Blende (0..255)",
        min=0, max=255,
        default=0,
        update=_mark_scls_modified
    )
    pad_byte: bpy.props.IntProperty(
        name="Pad/Flag",
        min=0, max=255,
        default=0,
        update=_mark_scls_modified
    )
    entry_index: bpy.props.IntProperty(default=-1)
    modified: bpy.props.BoolProperty(default=False)


class D2M_UL_SCLSList(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        split = layout.split(factor=0.45, align=True)
        split.label(text=f"[{index:02d}] {item.stage_name}", icon='WORLD')
        split.label(text=f"R{item.room_no:02d} | Sp:{item.spawn_id} | Fd:{item.fade_type}")


class D2M_OT_AddSCLS(bpy.types.Operator):
    bl_idname = "d2m.add_scls"
    bl_label = "SCLS-Eintrag hinzufügen"
    bl_description = "Fügt ein neues Szenenwechsel-Ziel am Ende der SCLS-Liste hinzu"

    def execute(self, context):
        item = context.scene.d2m_scls_items.add()
        item.stage_name = "R_SP01"
        item.room_no = 1
        item.spawn_id = 0
        item.fade_type = 0
        context.scene.d2m_scls_index = len(context.scene.d2m_scls_items) - 1
        return {'FINISHED'}


class D2M_OT_RemoveSCLS(bpy.types.Operator):
    bl_idname = "d2m.remove_scls"
    bl_label = "SCLS-Eintrag entfernen"
    bl_description = "Entfernt den ausgewählten SCLS-Eintrag"

    def execute(self, context):
        idx = context.scene.d2m_scls_index
        items = context.scene.d2m_scls_items
        if 0 <= idx < len(items):
            items.remove(idx)
            context.scene.d2m_scls_index = max(0, min(idx, len(items) - 1))
        return {'FINISHED'}


class D2M_OT_ApplySCLSToTrigger(bpy.types.Operator):
    bl_idname = "d2m.apply_scls_to_trigger"
    bl_label = "Index auf aktive Trigger-Box anwenden"
    bl_description = "Setzt den gewählten SCLS-Index als Ziel in den Parametern der aktiven scnChg-/Door-Box"

    def execute(self, context):
        obj = context.active_object
        idx = context.scene.d2m_scls_index
        if not obj or "tp_params" not in obj:
            self.report({'WARNING'}, tr("msg_no_trigger", "Bitte wähle zuerst ein SCLS-Trigger-Objekt in der Szene aus!", scene=context.scene))
            return {'CANCELLED'}
        try:
            cur_params = int(str(obj["tp_params"]), 16)
        except Exception:
            cur_params = 0xFFFFFFFF
        new_params = (cur_params & 0xFFFFFF00) | (idx & 0xFF)
        obj["tp_params"] = f"0x{new_params:08X}"
        self.report(
            {'INFO'},
            tr_fmt(
                "msg_scls_applied",
                "SCLS-Index [{idx:02d}] auf '{name}' gesetzt (Params: {params})",
                scene=context.scene,
                idx=idx,
                name=obj.name,
                params=obj["tp_params"]
            )
        )
        return {'FINISHED'}


class D2M_OT_SelectUnpackedDir(bpy.types.Operator):
    bl_idname = "d2m.select_unpacked_dir"
    bl_label = "Ungepackten Raum-Ordner wählen"
    bl_description = "Wählt einen entpackten Raum-Ordner aus overlay/ (mit dzr/, bmdr/, kcl/ oder losen Dateien)"

    directory: bpy.props.StringProperty(subtype='DIR_PATH')

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        chosen = bpy.path.abspath(self.directory).rstrip("\\/")
        context.scene.d2m_import_path = chosen
        self.report(
            {'INFO'},
            tr_fmt("msg_unpacked_selected", "Ungepackter Raum-Ordner gewählt: {path}", scene=context.scene, path=chosen)
        )
        return {'FINISHED'}


class D2M_OT_AddActor(bpy.types.Operator):
    bl_idname = "d2m.add_actor"
    bl_label = "Neuen Gegner/Actor platzieren"
    bl_description = "Erstellt einen neuen Spawnpunkt beim 3D-Cursor"

    def execute(self, context):
        col_dzr = get_or_create_collection("DZR_Actors")
        actor_type = context.scene.d2m_actor_preset
        empty = bpy.data.objects.new(f"[ACTR] {actor_type}", None)
        empty.empty_display_type = 'SINGLE_ARROW'
        empty.empty_display_size = 80.0
        empty.location = context.scene.cursor.location

        empty["tp_tag"] = "ACTR"
        empty["tp_name"] = actor_type
        empty["tp_params"] = "0xFFFFFF00"
        empty["tp_enemy_id"] = 0xFFFF

        col_dzr.objects.link(empty)
        for o in bpy.context.scene.objects:
            o.select_set(False)

        empty.select_set(True)
        context.view_layer.objects.active = empty
        return {'FINISHED'}

class D2M_OT_ImportRoom(bpy.types.Operator):
    bl_idname = "d2m.import_room"
    bl_label = "Raum / .ARC importieren"
    bl_description = "Entpackt eine .arc-Datei (oder liest einen Ordner) und lädt alle Raumdaten"

    def execute(self, context):
        src_path = bpy.path.abspath(context.scene.d2m_import_path)
        if not os.path.exists(src_path):
            self.report({'ERROR'}, tr("msg_no_source", "Bitte wähle zuerst eine .arc-Datei oder einen entpackten Raum-Ordner!", scene=context.scene))
            return {'CANCELLED'}

        unpacked_dir = resolve_unpacked_room_dir(src_path)
        if unpacked_dir:
            work_dir = unpacked_dir
        elif os.path.isfile(src_path) and src_path.lower().endswith(".arc"):
            base_name, _ = os.path.splitext(src_path)
            extract_dir = base_name + "_extracted"
            if os.path.exists(extract_dir):
                shutil.rmtree(extract_dir)
            subprocess.run([get_tool_path("wszst"), "extract", src_path, "-d", extract_dir, "--overwrite"], check=True)
            work_dir = extract_dir
        else:
            self.report({'ERROR'}, tr("msg_no_source", "Bitte wähle zuerst eine .arc-Datei oder einen entpackten Raum-Ordner!", scene=context.scene))
            return {'CANCELLED'}

        for col_name in ("Visual_Mesh", "Collision_Mesh", "DZR_Actors"):
            if col_name in bpy.data.collections:
                col = bpy.data.collections[col_name]
                for obj in list(col.objects):
                    bpy.data.objects.remove(obj, do_unlink=True)

        bmd_path = find_file_recursive(work_dir, "model.bmd")
        if bmd_path:
            bmd_dir = os.path.dirname(bmd_path)
            dae_path = os.path.join(bmd_dir, "model.dae")
            subprocess.run([get_tool_path("superbmd"), bmd_path, dae_path], cwd=bmd_dir, check=True)
            if not os.path.exists(dae_path):
                dae_path = next(
                    (os.path.join(r, f) for r, _, fs in os.walk(work_dir) for f in fs if f.lower().endswith(".dae")),
                    ""
                )
            print(f"[D2M] Gefundene DAE-Datei: '{dae_path}' (existiert: {os.path.exists(dae_path) if dae_path else False})")

            if dae_path and os.path.exists(dae_path):
                col_vis = get_or_create_collection("Visual_Mesh")
                new_objs = _import_dae_native_blender5(dae_path, col_vis)

                mat_json_path = (
                    find_file_recursive(bmd_dir, "materials.json")
                    or find_file_recursive(bmd_dir, "model_materials.json")
                )
                mats_list = []
                if mat_json_path and os.path.exists(mat_json_path):
                    with open(mat_json_path, "r", encoding="utf-8-sig", errors="ignore") as jf:
                        mats_list = json.load(jf)

                for obj in new_objs:
                    if obj.type == 'MESH':
                        for slot in obj.material_slots:
                            b_mat = slot.material
                            if not b_mat:
                                continue
                            clean_slot_name = re.sub(r'^m\d+', '', b_mat.name).strip()
                            m_entry = next(
                                (
                                    m for m in mats_list
                                    if isinstance(m, dict)
                                    and re.sub(r'^m\d+', '', str(m.get("Name", ""))).strip() == clean_slot_name
                                ),
                                None
                            )
                            bsdf = b_mat.node_tree.nodes.get("Principled BSDF") if b_mat.node_tree else None
                            tex_names = (m_entry.get("Textures") or m_entry.get("TextureNames") or []) if m_entry else []
                            first_tex = next((t for t in tex_names if t), None)
                            if bsdf and first_tex:
                                clean_tex = first_tex.split(":")[0].strip()
                                png_full = find_file_recursive(bmd_dir, clean_tex + ".png") or find_file_recursive(work_dir, clean_tex + ".png")

                                if png_full and os.path.exists(png_full) and not any(n.type == 'TEX_IMAGE' for n in b_mat.node_tree.nodes):
                                    tex_node = b_mat.node_tree.nodes.new('ShaderNodeTexImage')
                                    tex_node.image = bpy.data.images.load(png_full, check_existing=True)
                                    b_mat.node_tree.links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])


        kcl_path = find_file_recursive(work_dir, "room.kcl")
        if kcl_path and os.path.exists(kcl_path):
            with open(kcl_path, "rb") as f:
                kcl_data = f.read()

            if len(kcl_data) >= 0x3C:
                pos_off, nrm_off, prism_off, octree_off = struct.unpack(">IIII", kcl_data[0:16])
                real_prism_start = prism_off + 0x10
                candidates = [o for o in (pos_off, nrm_off, octree_off, len(kcl_data)) if o > real_prism_start]
                prism_end = min(candidates) if candidates else len(kcl_data)

                mesh = bpy.data.meshes.new("Room_Collision_Mesh")
                bm = bmesh.new()

                def read_vec(base_off, idx):
                    off = base_off + idx * 12
                    if off + 12 <= len(kcl_data):
                        return Vector(struct.unpack(">fff", kcl_data[off:off + 12]))
                    return None

                tri_count = 0
                for p_off in range(real_prism_start, prism_end - 15, 16):
                    length, p_idx, fn_idx, na_idx, nb_idx, nc_idx, _ = struct.unpack(">fHHHHHH", kcl_data[p_off:p_off + 16])
                    v0 = read_vec(pos_off, p_idx)
                    fn = read_vec(nrm_off, fn_idx)
                    na = read_vec(nrm_off, na_idx)
                    nb = read_vec(nrm_off, nb_idx)
                    nc = read_vec(nrm_off, nc_idx)

                    if not all((v0, fn, na, nb, nc)):
                        continue

                    d_ab = fn.cross(na)
                    d_ac = fn.cross(nb)
                    denom_b = d_ab.dot(nc)
                    denom_c = d_ac.dot(nc)
                    if abs(denom_b) < 1e-6 or abs(denom_c) < 1e-6:
                        continue

                    v1 = v0 + d_ab * (length / denom_b)
                    v2 = v0 + d_ac * (length / denom_c)

                    if (v1 - v0).length < 25000.0 and (v2 - v0).length < 25000.0:
                        bv0 = bm.verts.new(nintendo_to_blender_pos(*v0))
                        bv1 = bm.verts.new(nintendo_to_blender_pos(*v1))
                        bv2 = bm.verts.new(nintendo_to_blender_pos(*v2))
                        try:
                            bm.faces.new((bv0, bv1, bv2))
                            tri_count += 1
                        except ValueError:
                            pass

                print(f"[D2M] KCL geladen: {tri_count} Dreiecke")
                bm.to_mesh(mesh)
                bm.free()

                kcl_obj = bpy.data.objects.new("Room_Collision", mesh)
                kcl_obj.display_type = 'WIRE'
                col_kcl = get_or_create_collection("Collision_Mesh")
                col_kcl.objects.link(kcl_obj)

        import_dzr(find_file_recursive(work_dir, "room.dzr"))
        plc_path = find_file_recursive(work_dir, "room.plc")
        if plc_path and os.path.exists(plc_path):
            with open(plc_path, "rb") as f:
                context.scene["d2m_raw_plc"] = f.read().hex()

        col_vis = bpy.data.collections.get("Visual_Mesh")
        if col_vis:
            for o in bpy.context.scene.objects:
                o.select_set(False)
            imported_meshes = [o for o in col_vis.objects if o.type == 'MESH']
            for o in imported_meshes:
                o.select_set(True)
            if imported_meshes:
                bpy.context.view_layer.objects.active = next(iter(imported_meshes))
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

        if context.screen:
            for area in context.screen.areas:
                if area.type == 'VIEW_3D':
                    for space in area.spaces:
                        if space.type == 'VIEW_3D':
                            space.clip_start = 10.0
                            space.clip_end = 100000.0

        detected_stage, _ = infer_stage_and_room(src_path)
        if detected_stage and detected_stage.lower() != "test_blender_export_tp":
            context.scene.d2m_overlay_stage = detected_stage

        self.report({'INFO'}, tr("msg_import_ok", "Raum erfolgreich geladen!", scene=context.scene))
        return {'FINISHED'}

class D2M_OT_ExportRoom(bpy.types.Operator):
    bl_idname = "d2m.export_room"
    bl_label = "Kompletten Raum exportieren"
    bl_description = "Generiert model.bmd, room.kcl, room.dzr, room.plc und evt im Export-Ordner"

    def execute(self, context):
        base_out_dir = bpy.path.abspath(context.scene.d2m_export_dir)
        if not base_out_dir:
            self.report({'ERROR'}, tr("msg_no_export_dir", "Bitte zuerst einen Export-Ordner auswählen!", scene=context.scene))
            return {'CANCELLED'}

        src_path = bpy.path.abspath(context.scene.d2m_import_path)
        if not context.scene.d2m_pack_arc:
            _, r_name = infer_stage_and_room(src_path)
            if r_name and r_name.lower().endswith("_extracted"):
                r_name = r_name[:-10]
            archive_id = (r_name or "r00_00").lower()
            out_dir = os.path.join(base_out_dir, archive_id)
        else:
            out_dir = base_out_dir

        for sub in ("bmdr", "dzr", "evt", "kcl", "plc"):
            os.makedirs(os.path.join(out_dir, sub), exist_ok=True)

        for o in bpy.context.scene.objects:
            if o.mode != 'OBJECT':
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.mode_set(mode='OBJECT')

        src_base, _ = os.path.splitext(src_path)
        extract_dir = src_base + "_extracted" if os.path.isfile(src_path) else src_path
        orig_bmd = find_file_recursive(extract_dir, "model.bmd") or find_file_recursive(extract_dir, "model.bdl")
        bmd_export_dir = os.path.join(out_dir, "bmdr")
        bmd_out = os.path.join(bmd_export_dir, "model.bmd")
        col_vis = bpy.data.collections.get("Visual_Mesh")

        print(f"[D2M DEBUG] rebuild_bmd={context.scene.d2m_rebuild_bmd}, col_vis={col_vis}, objs={len(col_vis.objects) if col_vis else 0}", flush=True)

        if context.scene.d2m_rebuild_bmd and col_vis and len(col_vis.objects) > 0:
            for o in bpy.context.scene.objects:
                o.select_set(False)

            vis_meshes = [o for o in col_vis.objects if o.type == 'MESH']
            if vis_meshes:
                mat_json = find_file_recursive(extract_dir, "materials.json") or find_file_recursive(extract_dir, "model_materials.json")
                tex_headers = find_file_recursive(extract_dir, "tex_headers.json") or find_file_recursive(extract_dir, "model_tex_headers.json")

                copied_pngs = []
                if extract_dir and os.path.exists(extract_dir):
                    for r, _, files in os.walk(extract_dir):
                        for fn in files:
                            if fn.lower().endswith(".png"):
                                src_png = os.path.join(r, fn)
                                dst_png = os.path.join(bmd_export_dir, fn)
                                if os.path.abspath(src_png) != os.path.abspath(dst_png):
                                    shutil.copy2(src_png, dst_png)
                                    copied_pngs.append(dst_png)

                for img in bpy.data.images:
                    if img.filepath:
                        abs_img = bpy.path.abspath(img.filepath)
                        if os.path.exists(abs_img) and abs_img.lower().endswith(".png"):
                            dst_img = os.path.join(bmd_export_dir, os.path.basename(abs_img))
                            if not os.path.exists(dst_img):
                                shutil.copy2(abs_img, dst_img)
                                copied_pngs.append(dst_img)

                orig_mat_map = {}
                clean_mat_json_path = None
                clean_tex_headers_path = None

                if mat_json and os.path.exists(mat_json):
                    with open(mat_json, "r", encoding="utf-8-sig", errors="ignore") as jf:
                        mats_data = json.load(jf)

                    for m in mats_data:
                        if isinstance(m, dict) and "Name" in m:
                            full_name = str(m["Name"])
                            stripped_name = re.sub(r'^m\d+', '', full_name).strip()
                            orig_mat_map[stripped_name] = full_name
                            orig_mat_map[full_name] = full_name

                            for tex_key in ("Textures", "TextureNames"):
                                if tex_key in m and isinstance(m[tex_key], list):
                                    m[tex_key] = [
                                        t.split(":")[0].strip() if isinstance(t, str) else t
                                        for t in m[tex_key]
                    
                    
                    ]
                    temp_shader_cleanup = []
                    # Eigene Blender-Materialien ohne PNG-Textur automatisch mit einem 4x4-Farb-PNG versehen
                    custom_tex_list = []
                    if isinstance(mats_data, list):
                        known_mat_names = {str(m.get("Name", "")) for m in mats_data if isinstance(m, dict)}

                        for o in vis_meshes:
                            for slot in o.material_slots:
                                mat = slot.material
                                if not mat:
                                    continue
                                base_m = mat.name.split(".")[0].strip()
                                target_m = orig_mat_map.get(base_m, base_m)
                                if target_m in known_mat_names:
                                    continue

                                rgba = (1.0, 1.0, 1.0, 1.0)
                                if getattr(mat, "use_nodes", False) and mat.node_tree:
                                    bsdf = next((n for n in mat.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
                                    if bsdf and "Base Color" in bsdf.inputs:
                                        rgba = tuple(float(v) for v in bsdf.inputs["Base Color"].default_value)
                                else:
                                    rgba = tuple(float(v) for v in mat.diffuse_color)

                                tex_stem = re.sub(r'[^a-zA-Z0-9_]', '_', f"d2m_col_{target_m}")[:28]
                                png_path = os.path.join(bmd_export_dir, f"{tex_stem}.png")

                                # Altes gleichnamiges Image in Blender entfernen, damit save() sauber neu schreibt
                                old_im = bpy.data.images.get(tex_stem)
                                if old_im:
                                    bpy.data.images.remove(old_im)

                                tmp_img = bpy.data.images.new(name=tex_stem, width=4, height=4, alpha=True)
                                tmp_img.pixels = list(rgba) * 16
                                tmp_img.filepath_raw = png_path
                                tmp_img.file_format = 'PNG'
                                tmp_img.save()
                                copied_pngs.append(png_path)
                                custom_tex_list.append((target_m, tex_stem))
                                known_mat_names.add(target_m)

                                if not getattr(mat, "use_nodes", False):
                                    mat.use_nodes = True
                                nodes = mat.node_tree.nodes
                                links = mat.node_tree.links
                                bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
                                if not bsdf:
                                    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
                                tex_node = nodes.new('ShaderNodeTexImage')
                                tex_node.image = tmp_img
                                link = links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])
                                temp_shader_cleanup.append((mat, nodes, links, tex_node, link, tmp_img))

                        base_tpl = next(
                            (m for m in mats_data if isinstance(m, dict) and isinstance(m.get("TextureNames"), list) and len(m["TextureNames"]) == 8),
                            mats_data[0] if mats_data else None
                        )
                        for mat_name, tex_stem in custom_tex_list:
                            if base_tpl:
                                new_mat = copy.deepcopy(base_tpl)
                                new_mat["Name"] = mat_name
                                new_mat["TextureNames"] = [tex_stem, "", "", "", "", "", "", ""]
                                # Falls das Vorlagen-Material eine 2. Textur (Slot 1..7) nutzt, TevOrders auf TexMap0/Null begrenzen:
                                if isinstance(new_mat.get("TevOrders"), list):
                                    for idx_o, order in enumerate(new_mat["TevOrders"]):
                                        if isinstance(order, dict) and idx_o > 0:
                                            order["TexCoord"] = "Null"
                                            order["TexMap"] = "Null"
                                mats_data.append(new_mat)




                    # Aktualisierte mats_data inklusive eigener Farbmaterialien speichern
                    clean_mat_json_path = os.path.join(bmd_export_dir, "_temp_materials.json")
                    with open(clean_mat_json_path, "w", encoding="utf-8") as out_jf:
                        json.dump(mats_data, out_jf, indent=2)

                if tex_headers and os.path.exists(tex_headers):
                    with open(tex_headers, "r", encoding="utf-8-sig", errors="ignore") as tf:
                        tex_data = json.load(tf)

                    if isinstance(tex_data, list):
                        for th in tex_data:
                            if isinstance(th, dict) and "Name" in th and isinstance(th["Name"], str):
                                th["Name"] = th["Name"].split(":")[0].strip()
                        base_th = copy.deepcopy(tex_data[0]) if tex_data else None
                        for _, tex_stem in custom_tex_list:
                            if base_th:
                                new_th = copy.deepcopy(base_th)
                                new_th["Name"] = tex_stem
                                new_th["Format"] = "RGB565"
                                new_th["AlphaSetting"] = 0
                                tex_data.append(new_th)

                   
                    clean_tex_headers_path = os.path.join(bmd_export_dir, "_temp_tex_headers.json")
                    with open(clean_tex_headers_path, "w", encoding="utf-8") as out_tf:
                        json.dump(tex_data, out_tf, indent=2)

                for o in vis_meshes:
                    if o.data and o.data.users > 1:
                        o.data = o.data.copy()
                    o.select_set(True)
                    if len(o.material_slots) == 0:
                        mat = bpy.data.materials.get("D2M_Default_Mat") or bpy.data.materials.new("D2M_Default_Mat")
                        o.data.materials.append(mat)
                    for slot in o.material_slots:
                        mat = slot.material
                        if mat:
                            base_m = mat.name.split(".")[0].strip()
                            target_m_name = orig_mat_map.get(base_m, base_m)
                            if mat.name != target_m_name:
                                existing = bpy.data.materials.get(target_m_name)
                                if existing:
                                    slot.material = existing
                                    mat = existing
                                else:
                                    mat.name = target_m_name

                            if mat.use_nodes and mat.node_tree:
                                nodes = mat.node_tree.nodes
                                links = mat.node_tree.links
                                tex_node = next((n for n in nodes if n.type == 'TEX_IMAGE' and n.image), None)
                                bsdf = next((n for n in nodes if n.type == 'BSDF_PRINCIPLED'), None)
                                if tex_node and not bsdf:
                                    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
                                    out_node = next((n for n in nodes if n.type == 'OUTPUT_MATERIAL'), None)
                                    if out_node:
                                        links.new(bsdf.outputs['BSDF'], out_node.inputs['Surface'])
                                    links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])

                bpy.context.view_layer.objects.active = next(iter(vis_meshes))
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

                for o in vis_meshes:
                    me = o.data
                    if me and hasattr(me, "uv_layers"):
                        if len(me.uv_layers) == 0:
                            me.uv_layers.new(name="TEX0")
                        else:
                            me.uv_layers[0].name = "TEX0"
                    if me and hasattr(me, "color_attributes"):
                        if len(me.color_attributes) == 0:
                            ca = me.color_attributes.new(name="Col", type='BYTE_COLOR', domain='CORNER')
                            ca.data.foreach_set("color", [1.0, 1.0, 1.0, 1.0] * len(ca.data))


                arm_data = bpy.data.armatures.new("D2M_Temp_Armature")
                arm_obj = bpy.data.objects.new("skeleton_root", arm_data)
                bpy.context.scene.collection.objects.link(arm_obj)
                bpy.context.view_layer.objects.active = arm_obj
                bpy.ops.object.mode_set(mode='EDIT')
                bone = arm_data.edit_bones.new("world_root")
                bone.head = (0.0, 0.0, 0.0)
                bone.tail = (0.0, 100.0, 0.0)
                bpy.ops.object.mode_set(mode='OBJECT')

                temp_mods = []
                temp_vgroups = []
                for o in vis_meshes:
                    vg = o.vertex_groups.get("world_root")
                    if not vg:
                        vg = o.vertex_groups.new(name="world_root")
                        temp_vgroups.append((o, vg))
                    vg.add(list(range(len(o.data.vertices))), 1.0, 'REPLACE')
                    mod = o.modifiers.new(name="D2M_Temp_Arm", type='ARMATURE')
                    mod.object = arm_obj
                    temp_mods.append((o, mod))

                for o in bpy.context.scene.objects:
                    o.select_set(False)
                arm_obj.select_set(True)
                for o in vis_meshes:
                    o.select_set(True)
                bpy.context.view_layer.objects.active = arm_obj

                fbx_temp = os.path.join(bmd_export_dir, "temp_room.fbx")
                bpy.ops.export_scene.fbx(
                    filepath=fbx_temp,
                    use_selection=True,
                    use_active_collection=False,
                    global_scale=0.01,
                    apply_unit_scale=True,
                    axis_forward='-Z',
                    axis_up='Y',
                    bake_space_transform=True,
                    mesh_smooth_type='FACE',
                    use_mesh_modifiers=True,
                    add_leaf_bones=False,
                    bake_anim=False,
                    path_mode='COPY',
                    embed_textures=True
                )
                for mat, nodes, links, tex_node, link, tmp_img in temp_shader_cleanup:
                    try:
                        links.remove(link)
                        nodes.remove(tex_node)
                        bpy.data.images.remove(tmp_img)
                    except Exception:
                        pass

                for o, mod in temp_mods:
                    o.modifiers.remove(mod)
                for o, vg in temp_vgroups:
                    o.vertex_groups.remove(vg)
                bpy.data.objects.remove(arm_obj, do_unlink=True)
                bpy.data.armatures.remove(arm_data, do_unlink=True)

                for o in bpy.context.scene.objects:
                    o.select_set(False)

                cmd = [get_tool_path("superbmd"), fbx_temp, bmd_out, "--tristrip", "all"]
                if clean_mat_json_path and os.path.exists(clean_mat_json_path):
                    cmd += ["--mat", clean_mat_json_path]
                elif mat_json and os.path.exists(mat_json):
                    cmd += ["--mat", mat_json]
                if clean_tex_headers_path and os.path.exists(clean_tex_headers_path):
                    cmd += ["--texheader", clean_tex_headers_path]
                elif tex_headers and os.path.exists(tex_headers):
                    cmd += ["--texheader", tex_headers]


                print("[D2M SUPERBMD CMD]", cmd, flush=True)
                subprocess.run(cmd, cwd=bmd_export_dir, check=True)

                for tmp_f in [fbx_temp, clean_mat_json_path, clean_tex_headers_path] + copied_pngs:
                    if tmp_f and os.path.exists(tmp_f):
                        os.remove(tmp_f)

        elif orig_bmd and os.path.exists(orig_bmd):
            shutil.copy2(orig_bmd, bmd_out)
        orig_kcl = find_file_recursive(extract_dir, "room.kcl")
        kcl_out = os.path.join(out_dir, "kcl", "room.kcl")
        os.makedirs(os.path.dirname(kcl_out), exist_ok=True)
        if not export_kcl_from_collection(kcl_out, orig_kcl):
            print("[D2M KCL WARN] Fallback: Original-KCL kopiert!", flush=True)
            if orig_kcl and os.path.exists(orig_kcl):
                shutil.copy2(orig_kcl, kcl_out)



        plc_out = os.path.join(out_dir, "plc", "room.plc")
        orig_plc = find_file_recursive(extract_dir, "room.plc")
        if orig_plc and os.path.exists(orig_plc):
            shutil.copy2(orig_plc, plc_out)


        export_dzr(os.path.join(out_dir, "dzr", "room.dzr"))

        orig_evt_dir = os.path.normpath(os.path.join(os.path.dirname(orig_bmd), "..", "evt")) if orig_bmd else os.path.join(extract_dir, "evt")
        dst_evt_dir = os.path.join(out_dir, "evt")
        if os.path.exists(orig_evt_dir):
            if os.path.exists(dst_evt_dir):
                shutil.rmtree(dst_evt_dir)
            shutil.copytree(orig_evt_dir, dst_evt_dir)

        if context.scene.d2m_pack_arc:
            from gclib.rarc import RARC

            def _load_rarc_from_arc(arc_filepath):
                with open(arc_filepath, "rb") as af:
                    raw = af.read()
                if raw[:4] != b"RARC":
                    tmp_dec = os.path.join(out_dir, "_temp_src.rarc")
                    subprocess.run([get_tool_path("wszst"), "decompress", arc_filepath, "-d", tmp_dec, "--overwrite"], check=True)
                    with open(tmp_dec, "rb") as rf_dec:
                        raw = rf_dec.read()
                    if os.path.exists(tmp_dec):
                        os.remove(tmp_dec)
                return RARC(BytesIO(raw))

            def _patch_rarc_entries(rarc_obj):
                for sub in ("bmdr", "dzr", "kcl", "plc"):
                    src_sub = os.path.join(out_dir, sub)
                    if os.path.exists(src_sub):
                        for fn in os.listdir(src_sub):
                            if fn.lower().endswith((".bmd", ".kcl", ".dzr", ".plc")):
                                with open(os.path.join(src_sub, fn), "rb") as rf:
                                    new_bytes = rf.read()
                                for entry in rarc_obj.file_entries:
                                    if not entry.is_dir and entry.name.lower() == fn.lower():
                                        entry.data = BytesIO(new_bytes)

            if os.path.isfile(src_path) and src_path.lower().endswith(".arc"):
                rarc = _load_rarc_from_arc(src_path)
                _patch_rarc_entries(rarc)
                arc_name = os.path.basename(src_path)
            else:
                stage_name, room_name = infer_stage_and_room(src_path)
                if room_name and room_name.lower().endswith("_extracted"):
                    room_name = room_name[:-10]
                arc_name = f"{room_name or 'room'}.arc"
                orig_arc_found = ""

                addon_dir = os.path.dirname(os.path.abspath(__file__))
                studio_cfg = os.path.join(os.path.dirname(addon_dir), "studio", "config.json")
                if os.path.exists(studio_cfg) and stage_name and room_name:
                    try:
                        with open(studio_cfg, "r", encoding="utf-8") as cf:
                            orig_root = json.load(cf).get("Original", "").strip()
                        for cand in (
                            os.path.join(orig_root, "files", "res", "Stage", stage_name, arc_name),
                            os.path.join(orig_root, "res", "Stage", stage_name, arc_name),
                        ):
                            if os.path.exists(cand):
                                orig_arc_found = cand
                                break
                    except Exception:
                        pass

                if orig_arc_found:
                    rarc = _load_rarc_from_arc(orig_arc_found)
                    _patch_rarc_entries(rarc)
                else:
                    rarc = RARC()
                    rarc.add_root_directory()
                    root_node = next(iter(rarc.nodes))
                    for sub in ("bmdr", "dzr", "kcl", "plc"):
                        src_sub = os.path.join(out_dir, sub)
                        if os.path.isdir(src_sub):
                            dir_type = sub.upper().ljust(4)[:4]
                            sub_res = rarc.add_new_directory(sub, dir_type, root_node)
                            _, sub_node = sub_res if isinstance(sub_res, tuple) else (None, sub_res)
                            for fn in sorted(os.listdir(src_sub)):
                                if fn.lower().endswith((".bmd", ".kcl", ".dzr", ".plc")):
                                    with open(os.path.join(src_sub, fn), "rb") as rf:
                                        rarc.add_new_file(fn, BytesIO(rf.read()), sub_node)

            rarc.save_changes()
            rarc.data.seek(0)
            tmp_rarc = os.path.join(out_dir, "_temp_uncomp.rarc")
            with open(tmp_rarc, "wb") as wf:
                wf.write(rarc.data.read())

            arc_out = os.path.join(out_dir, arc_name)
            subprocess.run([get_tool_path("wszst"), "compress", tmp_rarc, "-d", arc_out, "--yaz0", "--overwrite"], check=True)
            if os.path.exists(tmp_rarc):
                os.remove(tmp_rarc)

            self.report(
                {'INFO'},
                tr_fmt("msg_export_ok", "Raum-Dateien & GCFT-RARC {name} erfolgreich nach {dir} exportiert!", scene=context.scene, name=arc_name, dir=out_dir)
            )
            return {'FINISHED'}

        self.report(
            {'INFO'},
            tr_fmt("msg_export_unpacked_ok", "Ungepackter Raumordner '{name}' erfolgreich nach {dir} exportiert!", scene=context.scene, name=os.path.basename(out_dir), dir=out_dir)
        )
        return {'FINISHED'}


class D2M_OT_ExportToOverlay(bpy.types.Operator):
    bl_idname = "d2m.export_to_overlay"
    bl_label = "Direkt ins Mod-Overlay exportieren"
    bl_description = "Exportiert den Raum und kopiert ihn direkt nach <Mod>/overlay/res/Stage/<Stage>/"

    def execute(self, context):
        mod_dir = detect_active_mod_dir()
        if not mod_dir:
            self.report({'ERROR'}, "Kein aktiver Mod-Ordner in studio/config.json gefunden!")
            return {'CANCELLED'}

        src_path = bpy.path.abspath(context.scene.d2m_import_path)
        _, room_name = infer_stage_and_room(src_path)
        stage_name = context.scene.d2m_overlay_stage.strip()
        if not stage_name or not room_name:
            self.report({'ERROR'}, "Bitte trage im Overlay-Feld einen gültigen Stage-Namen ein (z. B. R_SP01)!")
            return {'CANCELLED'}

        old_pack = getattr(context.scene, "d2m_pack_arc", True)
        old_rebuild = getattr(context.scene, "d2m_rebuild_bmd", False)
        unpacked_mode = getattr(context.scene, "d2m_overlay_unpacked", False)
        context.scene.d2m_pack_arc = not unpacked_mode
        context.scene.d2m_rebuild_bmd = True

        res = bpy.ops.d2m.export_room()
        context.scene.d2m_pack_arc = old_pack
        context.scene.d2m_rebuild_bmd = old_rebuild
        if res != {'FINISHED'}:
            return res


        base_out_dir = bpy.path.abspath(context.scene.d2m_export_dir)
        overlay_stage_dir = os.path.join(mod_dir, "overlay", "res", "Stage", stage_name)
        os.makedirs(overlay_stage_dir, exist_ok=True)

        if unpacked_mode:
            src_unpacked_dir = os.path.join(base_out_dir, room_name.lower())
            target_room_dir = os.path.join(overlay_stage_dir, room_name, room_name.lower())
            if os.path.exists(os.path.join(overlay_stage_dir, room_name)):
                shutil.rmtree(os.path.join(overlay_stage_dir, room_name))
            os.makedirs(target_room_dir, exist_ok=True)
            for sub in ("bmdr", "dzr", "evt", "kcl", "plc"):
                src_sub = os.path.join(src_unpacked_dir, sub)
                if os.path.exists(src_sub):
                    dst_sub = os.path.join(target_room_dir, sub)
                    shutil.copytree(src_sub, dst_sub)
            self.report({'INFO'}, f"Ungepackt ins Mod-Overlay exportiert: {target_room_dir}")

        else:
            arc_file = os.path.join(base_out_dir, f"{room_name}.arc")
            if not os.path.exists(arc_file):
                self.report({'ERROR'}, f"Erzeugte .arc nicht gefunden: {arc_file}")
                return {'CANCELLED'}
            dst_arc = os.path.join(overlay_stage_dir, f"{room_name}.arc")
            shutil.copy2(arc_file, dst_arc)
            self.report({'INFO'}, f"Ins Mod-Overlay exportiert: {dst_arc}")

        return {'FINISHED'}

class D2M_PT_MainPanel(bpy.types.Panel):
    bl_label = "Dusk2Moon RoomSuite"
    bl_idname = "D2M_PT_main_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Dusk2Moon"

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        box_cfg = layout.box()
        box_cfg.prop(
            scene, "d2m_show_settings",
            text=tr("sec_setup", "Tool-Pfade & Setup", scene=scene),
            icon="PREFERENCES", emboss=False
        )
        if scene.d2m_show_settings:
            box_cfg.prop(scene, "d2m_language", text=tr("lbl_language", "Sprache", scene=scene))
            box_cfg.prop(scene, "d2m_wszst_path")
            box_cfg.prop(scene, "d2m_superbmd_path")
            box_cfg.operator(
                "d2m.install_dependencies",
                text=tr("btn_install_deps", "Abhängigkeiten installieren (gclib)", scene=scene),
                icon="IMPORT"
            )

        box_imp = layout.box()
        box_imp.label(text=tr("sec_import", "1. Raum Importieren", scene=scene), icon="IMPORT")
        box_imp.prop(scene, "d2m_import_path", text=tr("lbl_source", "Quelle", scene=scene))
        box_imp.operator(
            "d2m.select_unpacked_dir",
            text=tr("btn_pick_unpacked", "Entpackten Raum-Ordner wählen...", scene=scene),
            icon="FILE_FOLDER"
        )
        box_imp.operator(
            "d2m.import_room",
            text=tr("btn_import_room", "Raum in Blender laden", scene=scene),
            icon="PLAY"
        )

        box_act = layout.box()
        box_act.label(text=tr("sec_actors", "2. Actor & Trigger Hinzufügen", scene=scene), icon="OBJECT_DATA")
        box_act.prop(scene, "d2m_actor_preset", text=tr("lbl_preset", "Vorlage", scene=scene))
        box_act.operator(
            "d2m.add_actor",
            text=tr("btn_add_actor", "Actor platzieren", scene=scene),
            icon="ADD"
        )

        box_scls = layout.box()
        box_scls.label(text=tr("sec_scls", "3. Raumübergänge (SCLS Exits)", scene=scene), icon="ARROW_LEFTRIGHT")
        row = box_scls.row()
        row.template_list("D2M_UL_SCLSList", "", scene, "d2m_scls_items", scene, "d2m_scls_index", rows=3)
        col = row.column(align=True)
        col.operator("d2m.add_scls", icon="ADD", text="")
        col.operator("d2m.remove_scls", icon="REMOVE", text="")
        box_scls.operator(
            "d2m.apply_scls_to_trigger",
            text=tr("btn_apply_scls", "SCLS-Daten auf Trigger übertragen", scene=scene),
            icon="CHECKMARK"
        )

        box_exp = layout.box()
        box_exp.label(text=tr("sec_export", "4. Raum Exportieren", scene=scene), icon="EXPORT")
        box_exp.prop(scene, "d2m_export_dir", text=tr("lbl_export_dir", "Export", scene=scene))
        box_exp.prop(scene, "d2m_rebuild_bmd", text=tr("chk_rebuild_bmd", "3D-Modell (model.bmd) neu bauen", scene=scene))
        box_exp.prop(scene, "d2m_pack_arc", text=tr("chk_pack_arc", "Zu .ARC packen (Yaz0)", scene=scene))
        box_exp.operator(
            "d2m.export_room",
            text=tr("btn_export_room", "Raum-Dateien exportieren", scene=scene),
            icon="FILE_TICK"
        )

        box_ov = layout.box()
        box_ov.label(text=tr("sec_overlay", "5. Dusklight Mod-Overlay", scene=scene), icon="MODIFIER")
        box_ov.prop(scene, "d2m_overlay_stage", text=tr("lbl_stage", "Stage", scene=scene))
        box_ov.prop(
            scene, "d2m_overlay_unpacked",
            text=tr("chk_overlay_unpacked", "Ungepackt ins Overlay (statt .arc)", scene=scene)
        )
        box_ov.operator(
            "d2m.export_to_overlay",
            text=tr("btn_export_overlay", "Direkt ins Mod-Overlay exportieren", scene=scene),
            icon="EXPORT"
        )


classes = (
    D2M_SCLS_Item,
    D2M_UL_SCLSList,
    D2M_OT_AddSCLS,
    D2M_OT_RemoveSCLS,
    D2M_OT_ApplySCLSToTrigger,
    D2M_OT_InstallDependencies,
    D2M_OT_SelectUnpackedDir,
    D2M_OT_ImportRoom,
    D2M_OT_AddActor,
    D2M_OT_ExportRoom,
    D2M_OT_ExportToOverlay,
    D2M_PT_MainPanel,
)

def _on_addon_lang_update(self, context):
    _D2M_LANG_CACHE["lang"] = ""
    _D2M_LANG_CACHE["strings"] = {}
    save_tool_paths(self)
    if context and context.screen:
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def register():
    print(f"[D2M] Dusk2Moon_RoomSuite geladen | Version: {bl_info.get('version')} | Pfad: {__file__}", flush=True)
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.d2m_import_path = bpy.props.StringProperty(
        name="Quelle (.arc oder Ordner)",
        description="Wähle direkt eine R01_00.arc Datei oder einen entpackten Ordner",
        subtype='FILE_PATH'
    )

    default_build_dir = os.path.join(tempfile.gettempdir(), "Dusk2Moon_Build")
    os.makedirs(default_build_dir, exist_ok=True)
    bpy.types.Scene.d2m_export_dir = bpy.props.StringProperty(
        name="Export-Ordner",
        description="Zielordner für die neu generierten Dateien",
        subtype='DIR_PATH',
        default=default_build_dir
    )

    bpy.types.Scene.d2m_actor_preset = bpy.props.EnumProperty(
        name="Actor-Vorlage",
        items=[
            ("carry00", "Krug / Topf (carry00)", "Zerbrechlicher Standard-Krug"),
            ("carry01", "Großer Krug (carry01)", "Großer zerbrechlicher Krug"),
            ("carry02", "Holzkiste (carry02)", "Zerbrechliche Holzkiste"),
            ("Pumpkin", "Kürbis (Pumpkin)", "Ordon-Kürbis zum Werfen"),
            ("tboxA0", "Schatztruhe klein (tboxA0)", "Kleine Schatztruhe"),
            ("E_oc", "Bokoblin (E_oc)", "Standard-Bokoblin mit Keule"),
            ("Npc_ne", "Katze (Npc_ne)", "Ordon-Katze"),
            ("Npc_tkj", "Goldenes Huhn (Npc_tkj)", "Gleit-Huhn"),
        ],
        default="carry00"
    )
    bpy.types.Scene.d2m_scls_items = bpy.props.CollectionProperty(type=D2M_SCLS_Item)
    bpy.types.Scene.d2m_scls_index = bpy.props.IntProperty(name="SCLS Index", default=0)

    bpy.types.Scene.d2m_pack_arc = bpy.props.BoolProperty(
        name="Zu .ARC packen (Yaz0)",
        description="Packt die exportierten Dateien automatisch über wszst.exe wieder in eine Yaz0-komprimierte .arc-Datei",
        default=False
    )
    bpy.types.Scene.d2m_rebuild_bmd = bpy.props.BoolProperty(
        name="3D-Modell (model.bmd) neu bauen",
        description="Kompiliert Visual_Mesh über SuperBMD neu in model.bmd",
        default=False
    )

    saved_paths = load_tool_paths()
    bpy.types.Scene.d2m_wszst_path = bpy.props.StringProperty(
        name="wszst.exe",
        subtype='FILE_PATH',
        default=saved_paths.get("wszst", ""),
        update=lambda self, ctx: save_tool_paths(self)
    )
    bpy.types.Scene.d2m_superbmd_path = bpy.props.StringProperty(
        name="SuperBMD.exe",
        subtype='FILE_PATH',
        default=saved_paths.get("superbmd", ""),
        update=lambda self, ctx: save_tool_paths(self)
    )
    bpy.types.Scene.d2m_show_settings = bpy.props.BoolProperty(
        name="Tool-Pfade & Setup",
        default=False
    )
    bpy.types.Scene.d2m_overlay_unpacked = bpy.props.BoolProperty(
        name="Ungepackt ins Overlay (statt .arc)",
        description="Kopiert bmdr/, dzr/ und kcl/ als Ordner statt als .arc in overlay/res/Stage/",
        default=False
    )
    bpy.types.Scene.d2m_overlay_stage = bpy.props.StringProperty(
        name="Stage-Ordner",
        description="Ziel-Stage im Mod-Overlay (z. B. R_SP01 oder F_SP103)",
        default="R_SP01"
    )

    avail_langs = get_available_addon_languages()
    lang_items = [(code, code.upper(), f"Language: {code.upper()}") for code in avail_langs]
    default_lang = saved_paths.get("language") or detect_studio_language()
    if default_lang not in avail_langs:
        default_lang = next(iter(avail_langs))

    bpy.types.Scene.d2m_language = bpy.props.EnumProperty(
        name="Sprache",
        items=lang_items,
        default=default_lang,
        update=_on_addon_lang_update
    )


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    for prop in (
        "d2m_import_path", "d2m_export_dir", "d2m_actor_preset",
        "d2m_scls_items", "d2m_scls_index", "d2m_pack_arc",
        "d2m_rebuild_bmd", "d2m_wszst_path", "d2m_superbmd_path",
        "d2m_show_settings", "d2m_overlay_unpacked", "d2m_overlay_stage",
        "d2m_language"
    ):
        if hasattr(bpy.types.Scene, prop):
            delattr(bpy.types.Scene, prop)


def open_d2m_sidebar():
    category_name = D2M_PT_MainPanel.bl_category
    wm = getattr(bpy.context, "window_manager", None)
    if not wm:
        return

    for window in wm.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        space.show_region_ui = True
                area.tag_redraw()

    def _activate_tab():
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    for region in area.regions:
                        if region.type == 'UI':
                            try:
                                region.active_panel_category = category_name
                            except Exception:
                                pass
                    area.tag_redraw()
        return None

    bpy.app.timers.register(_activate_tab, first_interval=0.15)


if __name__ == "__main__":
    register()
    bpy.app.timers.register(open_d2m_sidebar, first_interval=0.3)

    if "--" in sys.argv:
        extra_args = sys.argv[sys.argv.index("--") + 1:]
        if "--arc" in extra_args:
            arc_idx = extra_args.index("--arc") + 1
            if arc_idx < len(extra_args):
                passed_file = extra_args[arc_idx]
                _, raw_ext = os.path.splitext(passed_file)
                ext = raw_ext.lower()

                if ext in (".fbx", ".obj", ".dae", ".blend"):
                    def _import_custom_model():
                        open_d2m_sidebar()
                        if ext == ".fbx":
                            bpy.ops.import_scene.fbx(filepath=passed_file)
                        elif ext == ".obj":
                            bpy.ops.wm.obj_import(filepath=passed_file)
                        elif ext == ".dae":
                            _import_dae_native_blender5(passed_file, bpy.context.collection)
                        elif ext == ".blend":
                            with bpy.data.libraries.load(passed_file, link=False) as (data_from, data_to):
                                data_to.objects = data_from.objects
                            for obj in data_to.objects:
                                if obj is not None:
                                    bpy.context.collection.objects.link(obj)
                        return None

                    bpy.app.timers.register(_import_custom_model, first_interval=0.5)
                else:
                    bpy.context.scene.d2m_import_path = passed_file

                    def _auto_import():
                        if hasattr(bpy.ops, "d2m") and hasattr(bpy.ops.d2m, "import_room"):
                            bpy.ops.d2m.import_room()
                        return None

                    bpy.app.timers.register(_auto_import, first_interval=0.5)
