bl_info = {
    "name": "Dusk2Moon Room Suite (TP GC/Wii)",
    "author": "Feuerleger",
    "version": (1, 1, 0),
    "blender": (5, 3, 0),
    "location": "View3D > Sidebar (N) > Dusk2Moon",
    "description": "Importiert direkt .arc-Archive (inkl. Yaz0) und exportiert model.bmd, room.kcl, room.dzr und room.plc",
    "category": "Import-Export",
}

import bpy
import os
import struct
import shutil
import subprocess
import math
import re
from mathutils import Euler
import json
import os
import subprocess
import sys
import bpy
import tempfile

_D2M_LANG_CACHE = {"lang": "", "strings": {}}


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
        print(f"[D2M] Addon-Sprache aktiv: '{lang}' ({len(data)} Einträge aus {loc_dir})")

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


DEFAULT_TOOL_PATHS = {
    "wszst": "",
    "superbmd": "",
}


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
    """Gibt den aktuellen Pfad aus der Scene (oder aus der Config) zurück."""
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
    # 1:1 Maßstab passend zum importierten model.dae (nur Y und Z getauscht)
    return (nx, -nz, ny)


def blender_to_nintendo_pos(bx, by, bz):
    # 1:1 Maßstab zurück ins Nintendo-System
    return (bx, bz, -by)


def nintendo_to_blender_rot(rx, ry, rz):
    rad_x = (rx / 32768.0) * math.pi
    rad_y = (-rz / 32768.0) * math.pi
    rad_z = (ry / 32768.0) * math.pi
    return Euler((rad_x, rad_y, rad_z), 'XYZ')


def blender_to_nintendo_rot(euler):
    rx = int((euler.x / math.pi) * 32768.0)
    ry = int((euler.z / math.pi) * 32768.0)
    rz = int((-euler.y / math.pi) * 32768.0)
    rx = max(-32768, min(32767, rx))
    ry = max(-32768, min(32767, ry))
    rz = max(-32768, min(32767, rz))
    return (rx, ry, rz)


def find_file_recursive(root_dir, target_filename):
    for root, dirs, files in os.walk(root_dir):
        for f in files:
            if f.lower() == target_filename.lower():
                return os.path.join(root, f)
    return None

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
    byte_offset: bpy.props.IntProperty(default=-1)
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


def import_dzr(dzr_path):
    if not dzr_path or not os.path.exists(dzr_path):
        return
    with open(dzr_path, "rb") as f:
        data = f.read()

    bpy.context.scene["d2m_raw_dzr"] = data.hex()

    chunk_count = struct.unpack(">I", data[0:4])[0]
    col_dzr = get_or_create_collection("DZR_Actors")
    bpy.context.scene.d2m_scls_items.clear()
    bpy.context.scene.d2m_scls_index = 0
    if len(data) >= 4:
        scls_chunk_cnt, = struct.unpack(">I", data[:4])
        for ci in range(scls_chunk_cnt):
            coff = 4 + ci * 12
            if coff + 12 > len(data):
                break
            ctag = data[coff:coff + 4].decode("ascii", errors="replace")
            ccnt, c_off = struct.unpack(">II", data[coff + 4:coff + 12])
            if ctag == "SCLS":
                scls_end = c_off + ccnt * 12
                scls_slice = data[c_off:min(len(data), scls_end + 32)]
                for m in re.finditer(rb"([A-Za-z0-9_]{4,8})\x00", scls_slice):
                    if len(bpy.context.scene.d2m_scls_items) >= ccnt:
                        break
                    stg_str = m.group(1).decode("ascii", errors="ignore")
                    abs_start = c_off + m.start()
                    abs_nul = c_off + m.end() - 1
                    if abs_nul + 5 <= len(data):
                        # Nach \x00 folgt bei 6-stelligen Namen noch ein Füll-Nullbyte, dann Spawn, Room, Fade
                        pad_skip = 2 if len(stg_str) <= 6 else 1
                        sp_id = data[abs_nul + pad_skip]
                        rm_no = data[abs_nul + pad_skip + 1]
                        fd_tp = data[abs_nul + pad_skip + 2]
                        it = bpy.context.scene.d2m_scls_items.add()
                        it["stage_name"] = stg_str
                        it["spawn_id"] = sp_id
                        it["room_no"] = rm_no
                        it["fade_type"] = fd_tp
                        it["pad_byte"] = 0
                        it["byte_offset"] = abs_start - c_off
                        it["modified"] = False


    col_meta = get_or_create_collection("DZR_Exits_Cams")

    # Alle TOC-Einträge vorab lesen, um die exakte Chunk-Länge zu kennen
    toc_entries = []
    for i in range(chunk_count):
        toc_off = 4 + i * 12
        tag = data[toc_off:toc_off + 4].decode("ascii", errors="ignore")
        count, offset = struct.unpack(">II", data[toc_off + 4:toc_off + 12])
        toc_entries.append((tag, count, offset))

    for i, (tag, count, offset) in enumerate(toc_entries):
        if count == 0:
            continue
        next_offset = toc_entries[i + 1][2] if i + 1 < len(toc_entries) else len(data)
        stride = (next_offset - offset) // count

        # Nur echte Spawn-/Objekt-Chunks (32 oder 36 Bytes) als 3D-Objekte laden
        if tag in ("ACTR", "PLYR", "TRES", "TGOB") or tag.startswith(("ACT", "TRE")):
            for j in range(count):
                entry_off = offset + j * 32
                name_bytes, params, x, y, z, rx, ry, rz, enemy_id = struct.unpack(
                    ">8sIfffhhhH", data[entry_off:entry_off + 32]
                )
                actor_name = name_bytes.split(b"\x00")[0].decode("ascii", errors="ignore")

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
                name_bytes, params, x, y, z, rx, ry, rz, enemy_id, sx, sy, sz, pad = struct.unpack(
                    ">8sIfffhhhHBBBB", data[entry_off:entry_off + 36]
                )
                actor_name = name_bytes.split(b"\x00")[0].decode("ascii", errors="ignore")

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
            stride = int(obj.get("tp_stride", 36 if (tag in ("SCOB", "TGSB", "AROB", "TGDR") or tag.startswith("SCO")) else 32))
            if tag not in grouped:
                grouped[tag] = []

            name_str = obj.get("tp_name", "E_oc")[:8]
            name_bytes = name_str.encode("ascii", errors="ignore").ljust(8, b"\x00")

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
                grouped[tag].append(packed)
            else:
                packed = struct.pack(">8sIfffhhhH", name_bytes, params, x, y, z, rx, ry, rz, enemy_id)
                grouped[tag].append(packed)


    chunks = []
    if raw_hex:
        orig_data = bytes.fromhex(raw_hex)
        orig_count = struct.unpack(">I", orig_data[0:4])[0]

        orig_toc = []
        for i in range(orig_count):
            toc_off = 4 + i * 12
            tag = orig_data[toc_off:toc_off + 4].decode("ascii", errors="ignore")
            c_num, c_off = struct.unpack(">II", orig_data[toc_off + 4:toc_off + 12])
            orig_toc.append({"index": i, "tag": tag, "count": c_num, "offset": c_off})

        all_offsets = sorted({x["offset"] for x in orig_toc if x["count"] > 0 and x["offset"] > 0})
        raw_payloads = {}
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
                if len(grouped[tag]) > 0:
                    chunks.append((tag, len(grouped[tag]), b"".join(grouped[tag])))
                grouped[tag] = []
            else:
                chunks.append((tag, item["count"], raw_payloads[tag]))

    for tag, entries in grouped.items():
        if len(entries) > 0:
            chunks.append((tag, len(entries), b"".join(entries)))

    # Fehlende Objekt-Archive als OBJA-Chunk in room.dzr ergänzen
    needed_archives = set()
    if col_dzr:
        for obj in col_dzr.objects:
            aname = str(obj.get("tp_name", "")).strip()
            if aname in ACTOR_TO_ARCHIVE:
                needed_archives.add(ACTOR_TO_ARCHIVE[aname][:8])

    if needed_archives:
        obja_idx = next((idx for idx, c in enumerate(chunks) if c[0] in ("OBJA", "OBJG")), None)
        if obja_idx is not None:
            tag, cnt, pay = chunks[obja_idx]
            pay_ba = bytearray(pay)
            existing = {pay_ba[i * 8:(i + 1) * 8].split(b"\x00", 1)[0].decode("ascii", errors="ignore").lower() for i in range(cnt)}
            for arch in sorted(needed_archives):
                if arch.lower() not in existing:
                    pay_ba += arch.encode("ascii")[:8].ljust(8, b"\x00")
                    cnt += 1
            chunks[obja_idx] = (tag, cnt, bytes(pay_ba))
        else:
            pay_ba = bytearray()
            for arch in sorted(needed_archives):
                pay_ba += arch.encode("ascii")[:8].ljust(8, b"\x00")
            chunks.append(("OBJA", len(needed_archives), bytes(pay_ba)))

    # SCLS-Chunk an seiner Original-Position in chunks aktualisieren (12 Bytes pro Eintrag!)
    scls_items = bpy.context.scene.d2m_scls_items
    scls_idx = next((idx for idx, (t, cnt, pay) in enumerate(chunks) if t == "SCLS"), None)
    if scls_idx is not None and len(scls_items) > 0:
        tag, cnt, pay = chunks[scls_idx]
        scls_payload = bytearray(pay)
        for it in scls_items:
            if it.get("modified", False) and it.byte_offset >= 0:
                nul_pos = scls_payload.find(b"\x00", it.byte_offset)
                if nul_pos != -1:
                    stg_len = nul_pos - it.byte_offset
                    pad_skip = 2 if stg_len <= 6 else 1
                    if nul_pos + pad_skip + 3 <= len(scls_payload):
                        new_stg = it.stage_name.encode("ascii", errors="ignore")[:stg_len].ljust(stg_len, b"\x00")
                        scls_payload[it.byte_offset:nul_pos] = new_stg
                        scls_payload[nul_pos + pad_skip] = it.spawn_id & 0xFF
                        scls_payload[nul_pos + pad_skip + 1] = it.room_no & 0xFF
                        scls_payload[nul_pos + pad_skip + 2] = it.fade_type & 0xFF
        chunks[scls_idx] = ("SCLS", cnt, bytes(scls_payload))

    # Original-PLYR-Spawn-IDs exakt bewahren und nur Position + Y-Rotation aktualisieren
    if raw_hex and "PLYR" in raw_payloads and len(raw_payloads["PLYR"]) > 0:
        plyr_ba = bytearray(raw_payloads["PLYR"])
        plyr_objs = [o for o in col_dzr.objects if o.get("tp_tag") == "PLYR"] if col_dzr else []
        for idx_p, pobj in enumerate(plyr_objs):
            off_p = idx_p * 32
            if off_p + 32 <= len(plyr_ba):
                tx, ty, tz = pobj.location.x, pobj.location.z, -pobj.location.y
                ry = int((math.degrees(pobj.rotation_euler.z) % 360.0) / 360.0 * 65536.0) & 0xFFFF
                struct.pack_into(">fff", plyr_ba, off_p + 12, tx, ty, tz)
                struct.pack_into(">H", plyr_ba, off_p + 26, ry)
        plyr_idx = next((idx for idx, (t, cnt, pay) in enumerate(chunks) if t == "PLYR"), None)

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

            # 1. model.bmd suchen und über SuperBMD als .dae laden
        bmd_path = find_file_recursive(work_dir, "model.bmd")
        if bmd_path:
            subprocess.run([get_tool_path("superbmd"), bmd_path], cwd=os.path.dirname(bmd_path), check=True)
            dae_path = os.path.splitext(bmd_path)[0] + ".dae"
            
            if os.path.exists(dae_path):
                 # URL-kodierte Laufwerksbuchstaben (G%3a\...) in model.dae vor dem Import reparieren
                import urllib.parse, re
                with open(dae_path, "r", encoding="utf-8", errors="ignore") as df:
                    dae_raw = df.read()

                def fix_init_path(m):
                    raw_path = urllib.parse.unquote(m.group(1)).replace("\\", "/")
                    return f"<init_from>{raw_path}</init_from>"

                dae_fixed = re.sub(r"<init_from>(.*?)</init_from>", fix_init_path, dae_raw, flags=re.IGNORECASE)
                                # Ersetzt SuperBMDs Dummy-Symbol "theresonlyone" durch den echten Materialnamen aus target="#..."
                def fix_theresonlyone(block_m):
                    block = block_m.group(0)
                    t_m = re.search(r'<instance_material\b[^>]*symbol="([^"]+)"[^>]*target="#([^"]+)"', block)
                    if t_m:
                        sym, tgt = t_m.group(1), t_m.group(2)
                        real_name = tgt.replace("-material", "")
                        block = block.replace(f'symbol="{sym}"', f'symbol="{real_name}"')
                        # Auch im verknüpften <geometry> das material="theresonlyone" auf real_name setzen
                        g_m = re.search(r'url="#(meshId\d+)(?:-skin)?"', block)
                        if g_m:
                            nonlocal dae_fixed
                            g_id = g_m.group(1)
                            dae_fixed = re.sub(
                                rf'(<geometry\b[^>]*id="{g_id}"[^>]*>.*?)material="{re.escape(sym)}"',
                                rf'\1material="{real_name}"',
                                dae_fixed,
                                count=1,
                                flags=re.DOTALL
                            )
                    return block

                dae_fixed = re.sub(
                    r'<instance_(?:geometry|controller)\b.*?</instance_(?:geometry|controller)>',
                    fix_theresonlyone,
                    dae_fixed,
                    flags=re.DOTALL
                )

                if dae_fixed != dae_raw:
                    with open(dae_path, "w", encoding="utf-8") as df:
                        df.write(dae_fixed)

                before_objs = set(bpy.data.objects)
                bpy.ops.import_scene.collada(filepath=dae_path)
                new_objs = set(bpy.data.objects) - before_objs


                col_vis = get_or_create_collection("Visual_Mesh")
                for obj in new_objs:
                    for c in list(obj.users_collection):
                        c.objects.unlink(obj)
                    col_vis.objects.link(obj)

                # Leere Hilfs-Collection "model.dae" aufräumen
                if "model.dae" in bpy.data.collections:
                    bpy.data.collections.remove(bpy.data.collections["model.dae"])

                # Exakte Zuordnung über die 23 <instance_material>-Tags (inkl. mXX-Präfix-Bereinigung)
                import re, json
                bmd_dir = os.path.dirname(dae_path)
                mat_json_path = os.path.join(bmd_dir, "model_materials.json")

                mats_list = []
                if os.path.exists(mat_json_path):
                    with open(mat_json_path, "r", encoding="utf-8-sig", errors="ignore") as jf:
                        mats_list = json.load(jf)

                ordered_mats = [
                    re.sub(r'^m\d+', '', m.replace("-material", ""))
                    for m in re.findall(r'<instance_material\b[^>]*target="#([^"]+)"', dae_fixed)
                ]

                for obj in new_objs:
                    if obj.type == 'MESH':
                        idx_m = re.search(r'meshId(\d+)', obj.name) or re.search(r'meshId(\d+)', obj.data.name)
                        if idx_m:
                            idx = int(idx_m.group(1))
                            m_name = ordered_mats[idx] if idx < len(ordered_mats) else None
                            if m_name:
                                m_entry = next((m for m in mats_list if isinstance(m, dict) and m.get("Name") == m_name), None)
                                b_mat = bpy.data.materials.get(m_name) or bpy.data.materials.new(name=m_name)
                                if hasattr(b_mat, "use_nodes"):
                                    b_mat.use_nodes = True

                                bsdf = b_mat.node_tree.nodes.get("Principled BSDF")
                                tex_names = m_entry.get("TextureNames", []) if m_entry else []
                                first_tex = next((t for t in tex_names if t), None)
                                if bsdf and first_tex:
                                    png_full = os.path.join(bmd_dir, first_tex + ".png")
                                    if os.path.exists(png_full) and not any(n.type == 'TEX_IMAGE' for n in b_mat.node_tree.nodes):
                                        tex_node = b_mat.node_tree.nodes.new('ShaderNodeTexImage')
                                        tex_node.image = bpy.data.images.load(png_full, check_existing=True)
                                        b_mat.node_tree.links.new(tex_node.outputs['Color'], bsdf.inputs['Base Color'])

                                obj.data.materials.clear()
                                obj.data.materials.append(b_mat)



                                

               # 2. room.kcl exakt nach JSystem-Spezifikation parsen & als sauberes Mesh + Materialien laden
        kcl_path = find_file_recursive(work_dir, "room.kcl")
        if kcl_path and os.path.exists(kcl_path):
            with open(kcl_path, "rb") as f:
                kcl_data = f.read()

            if len(kcl_data) >= 0x3C:
                import bmesh
                from mathutils import Vector

                pos_off, nrm_off, prism_off, octree_off = struct.unpack(">IIII", kcl_data[0:16])
                # In JSystem KCL ist der erste Eintrag (Index 0) ein 0x10-Byte-Dummy, daher +0x10
                real_prism_start = prism_off + 0x10

                # Ende der Prism-Sektion = nächstgrößerer Offset im Header nach real_prism_start
                candidates = [o for o in (pos_off, nrm_off, octree_off, len(kcl_data)) if o > real_prism_start]
                prism_end = min(candidates) if candidates else len(kcl_data)

                mesh = bpy.data.meshes.new("Room_Collision_Mesh")
                bm = bmesh.new()

                def read_vec(base_off, idx):
                    off = base_off + idx * 12
                    if off + 12 <= len(kcl_data):
                        return Vector(struct.unpack(">fff", kcl_data[off:off+12]))
                    return None

                tri_count = 0
                for p_off in range(real_prism_start, prism_end - 15, 16):
                    length, p_idx, fn_idx, na_idx, nb_idx, nc_idx, flag = struct.unpack(">fHHHHHH", kcl_data[p_off:p_off+16])
                    v0 = read_vec(pos_off, p_idx)
                    fn = read_vec(nrm_off, fn_idx)
                    na = read_vec(nrm_off, na_idx)
                    nb = read_vec(nrm_off, nb_idx)
                    nc = read_vec(nrm_off, nc_idx)

                    if not all((v0, fn, na, nb, nc)):
                        continue

                    # Exakte Nintendo JSystem KCL Dreiecks-Rekonstruktion:
                    # Kante A->B liegt in Ebene(fn) & Ebene(na) => Richtung = fn x na
                    # Kante A->C liegt in Ebene(fn) & Ebene(nb) => Richtung = fn x nb
                    # Länge `length` ist der Abstand von A entlang nc bis zur Gegenkante B-C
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

                print(f"[D2M] KCL geladen: {tri_count} Dreiecke (Offsets: pos={hex(pos_off)}, nrm={hex(nrm_off)}, prism={hex(prism_off)}, oct={hex(octree_off)})")
                bm.to_mesh(mesh)
                bm.free()

                kcl_obj = bpy.data.objects.new("Room_Collision", mesh)
                kcl_obj.display_type = 'WIRE'
                col_kcl = get_or_create_collection("Collision_Mesh")
                col_kcl.objects.link(kcl_obj)





        # 3. room.dzr suchen und laden
        dzr_path = find_file_recursive(work_dir, "room.dzr")
        import_dzr(dzr_path)

        # 4. room.plc suchen und merken
        plc_path = find_file_recursive(work_dir, "room.plc")
        if plc_path and os.path.exists(plc_path):
            with open(plc_path, "rb") as f:
                context.scene["d2m_raw_plc"] = f.read().hex()
        # Allen importierten Raum-Meshes direkt Apply All Transforms geben (gleiche Basis wie neue Objekte)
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
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        space.clip_start = 10.0
                        space.clip_end = 100000.0
                        
                def _auto_import():
                    open_d2m_sidebar()
                    if hasattr(bpy.ops, "d2m") and hasattr(bpy.ops.d2m, "import_room"):
                        print("[D2M] Starte Auto-Import: bpy.ops.d2m.import_room()")
                        bpy.ops.d2m.import_room()
                    open_d2m_sidebar()
                    return None
        detected_stage, _ = infer_stage_and_room(src_path)
        if detected_stage and detected_stage.lower() != "test_blender_export_tp":
            context.scene.d2m_overlay_stage = detected_stage

        self.report({'INFO'}, tr("msg_import_ok", "Raum erfolgreich geladen!", scene=context.scene))
        return {'FINISHED'}


def export_kcl_from_collection(kcl_filepath, orig_kcl_path=None):
    import struct, bmesh
    from mathutils import Vector

    col_kcl = bpy.data.collections.get("Collision_Mesh")
    if not col_kcl:
        return False

    # Nur NEUE Kollisionsobjekte einsammeln (alles in Collision_Mesh außer dem importierten "Room_Collision")
    new_kcl_objs = [o for o in col_kcl.objects if o.type == 'MESH' and o.name != "Room_Collision"]

    # Wenn keine neuen Kollisionsobjekte da sind -> Original-KCL unverändert kopieren!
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

    # Original-Header lesen (56 Bytes = 0x38)
    pos_off, nrm_off, prism_off, octree_off = struct.unpack(">IIII", orig_data[0:16])
    version_val, = struct.unpack(">I", orig_data[0x10:0x14])
    min_x, min_y, min_z = struct.unpack(">fff", orig_data[0x14:0x20])
    x_mask, y_mask, z_mask = struct.unpack(">III", orig_data[0x20:0x2C])
    x_shift, y_shift, z_shift = struct.unpack(">III", orig_data[0x2C:0x38])

    # Bestehende Positions-, Normalen- und Prisma-Sektionen extrahieren
    real_prism_start = prism_off + 0x10
    pos_bytes = bytearray(orig_data[pos_off:nrm_off])
    nrm_bytes = bytearray(orig_data[nrm_off:real_prism_start])
    prism_bytes = bytearray(orig_data[real_prism_start:octree_off])
    octree_bytes = bytearray(orig_data[octree_off:])

    orig_pos_count = len(pos_bytes) // 12
    orig_nrm_count = len(nrm_bytes) // 12
    orig_prism_count = len(prism_bytes) // 16
    
    default_flag = 0x0000
    if len(prism_bytes) >= 32:
        default_flag, = struct.unpack(">H", prism_bytes[30:32])

    # Neue Dreiecke aus Blender (z. B. Cube.002) konvertieren & anhängen
    new_prism_indices = []
    depsgraph = bpy.context.evaluated_depsgraph_get()

    for obj in new_kcl_objs:
        eval_obj = obj.evaluated_get(depsgraph)
        mesh = eval_obj.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.transform(obj.matrix_world)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])

        for face in bm.faces:
            if len(face.verts) != 3:
                continue
            v0_b, v1_b, v2_b = [v.co for v in face.verts]
            v0 = Vector((v0_b.x, v0_b.z, -v0_b.y))
            v1 = Vector((v1_b.x, v1_b.z, -v1_b.y))
            v2 = Vector((v2_b.x, v2_b.z, -v2_b.y))

            # 1. Blenders face.normal (zeigt nach außen!) -> Nintendo (X, Z, -Y)
            bfn = (obj.matrix_world.to_3x3() @ face.normal).normalized()
            fn = Vector((bfn.x, bfn.z, -bfn.y))
            if fn.length < 1e-6:
                continue
            fn.normalize()

            # 2. Dreiecks-Wicklung an fn ausrichten (verhindert 100% aller gespiegelten Ausreißer-Flächen!)
            #    Im Rechtssystem (X, Z, -Y) gilt: (v1 - v0) x (v2 - v0) zeigt in Richtung +fn
            if (v1 - v0).cross(v2 - v0).dot(fn) < 0:
                v1, v2 = v2, v1

            # 3. Exakte Kanten-Normalen (fn x na = +(v1-v0), fn x nb = +(v2-v0))
            na = (v1 - v0).cross(fn)
            if na.length < 1e-6:
                continue
            na.normalize()
            if fn.cross(na).dot(v1 - v0) < 0:
                na = -na

            nb = (v2 - v0).cross(fn)
            if nb.length < 1e-6:
                continue
            nb.normalize()
            if fn.cross(nb).dot(v2 - v0) < 0:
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
        eval_obj.to_mesh_clear()

    if not new_prism_indices:
        shutil.copy2(orig_kcl_path, kcl_filepath)
        return True
    # Alle Blatt-Ziel-Offsets in octree_bytes sammeln (ohne falsche Annahmen über blk_start)
    # Octree rekursiv ab Wurzelblock (Offset 0) durchlaufen -> kennt jeden exakten block_start!
    leaf_targets = set()
    leaf_refs = []  # Liste von (node_off, block_start, target_off)
    visited_blocks = set()

    # Exakte Anzahl der Wurzel-Zellen aus dem Original-Header berechnen (bei Seras Laden: 4 * 1 * 4 = 16!)
    nx_root = max(1, (((~x_mask) & 0xFFFFFFFF) + 1) >> x_shift)
    ny_root = max(1, (((~y_mask) & 0xFFFFFFFF) + 1) >> x_shift)
    nz_root = max(1, (((~z_mask) & 0xFFFFFFFF) + 1) >> x_shift)
    root_node_count = nx_root * ny_root * nz_root

    leaf_targets = set()
    leaf_refs = []
    visited_blocks = set()

    def walk_octree(block_start, child_count=8):
        if (block_start, child_count) in visited_blocks or block_start + (child_count * 4) > len(octree_bytes):
            return
        visited_blocks.add((block_start, child_count))
        for i in range(child_count):
            node_off = block_start + i * 4
            val, = struct.unpack(">I", octree_bytes[node_off:node_off+4])
            if val & 0x80000000:
                target = block_start + (val & 0x7FFFFFFF) + 2
                if 0 <= target < len(octree_bytes):
                    leaf_targets.add(target)
                    leaf_refs.append((node_off, block_start, target))
            elif val != 0:
                walk_octree(block_start + val, 8)

    walk_octree(0, root_node_count)

    if leaf_targets:
        first_leaf = min(leaf_targets)
        node_table = bytearray(octree_bytes[:first_leaf])
        old_lists = octree_bytes[first_leaf:]
        new_lists = bytearray()
        new_extra_bytes = b"".join(struct.pack(">H", idx) for idx in new_prism_indices)
        
        old_to_new_off = {}
        cursor = 0
        while cursor + 1 < len(old_lists):
            new_lists += new_extra_bytes
            while cursor + 1 < len(old_lists):
                old_abs = first_leaf + cursor
                new_abs = first_leaf + len(new_lists)
                old_to_new_off[old_abs] = new_abs

                entry, = struct.unpack(">H", old_lists[cursor:cursor+2])
                cursor += 2
                if entry == 0xFFFF:
                    new_lists += struct.pack(">H", 0xFFFF)
                    break
                else:
                    new_lists += struct.pack(">H", entry)


        updated_nodes = 0
        for (node_off, block_start, old_target) in leaf_refs:
            if old_target in old_to_new_off and node_off + 4 <= len(node_table):
                new_rel = (old_to_new_off[old_target] - block_start) - 2
                struct.pack_into(">I", node_table, node_off, 0x80000000 | new_rel)
                updated_nodes += 1

        print(f"[D2M] {len(new_prism_indices)} neue Kollisions-Dreiecke in {updated_nodes} Octree-Blätter eingehängt!")
        octree_bytes = node_table + new_lists
    else:
        print("[D2M WARNUNG] Keine Octree-Blätter gefunden!")


    # Neue Prisma-Indizes an alle bestehenden Blatt-Listen im Original-Octree anhängen
    # (Jede Blatt-Liste endet mit 0xFFFF -> wir ersetzen 0xFFFF durch die neuen Indizes + 0xFFFF
    # und aktualisieren alle Blatt-Offsets in den Octree-Knoten!)
    # Einfacher & ohne Offset-Verschiebung: Am Ende von octree_bytes eine gemeinsame Zusatz-Liste anhängen
    # oder die Blatt-Offsets sauber neu verketten:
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


# Zuordnung: echter TP-DZR-Actor-Name (tp_name) -> benötigtes Objekt-Archiv (max. 8 Zeichen, ohne .arc)
ACTOR_TO_ARCHIVE = {
    # Krüge, Kisten, Fässer & tragbare Objekte (carry00..carry13)
    "carry00": "J_tubo_0",   # Standard-Krug (oder Obj_otubo / J_tubo_00)
    "carry01": "O_tuboB",    # Großer Krug
    "carry02": "Kkiba_00",   # Holzkiste
    "carry04": "J_dokuro",   # Totenschädel
    "carry05": "J_taru00",   # Holzfass
    "carry06": "O_tuboS",    # Kleiner Krug
    "carry07": "J_tubo_0",   # Spezial-Krug
    "carry08": "K_tubo02",   # Verzierte Vase
    "carry09": "D_aotubo",   # Dungeon-Krug
    "Pumpkin": "pumpkin",    # Ordon-Kürbis
    "BbKago": "BbKago",      # Korb
    "OnKago": "OnKago",      # Korb 2
    # Truhen & Fackeln
    "tboxA0": "Dalways",     # Kleine Truhe
    "tboxB0": "Dalways",     # Große Truhe
    "tboxC0": "Dalways",     # Boss-Truhe
    "candlL2": "L2candl",    # Fackel / Kerze
    "candlL3": "L3candl",    # Wandfackel
    # Standard-Gegner & Tiere
    "E_oc": "E_oc",          # Bokoblin
    "E_gb": "E_gb",          # Bulblin
    "E_hb": "E_hb",          # Deku-Baba
    "E_rd": "E_rd",          # ReDead
    "E_sf": "E_sf",          # Stalfos
    "E_tk": "E_tk",          # Tektite
    "E_ba": "E_ba",          # Keese (Fledermaus)
    "E_bu": "E_bu",          # Bubble
    "Npc_ne": "npc_ne",      # Katze
    "Npc_tkj": "npc_tk",     # Goldenes Huhn
    "Ni": "ni",              # Normales Huhn
}


def update_stage_obja_if_needed(src_room_arc, export_dir):
    col_dzr = bpy.data.collections.get("DZR_Actors")
    if not col_dzr or not src_room_arc or not os.path.isfile(src_room_arc):
        return None

    # Benötigte Archive aus allen platzierten DZR-Actors (tp_name) ermitteln
    needed_archives = set()
    for obj in col_dzr.objects:
        actor_name = str(obj.get("tp_name", "")).strip()
        if actor_name in ACTOR_TO_ARCHIVE:
            needed_archives.add(ACTOR_TO_ARCHIVE[actor_name][:8])

    if not needed_archives:
        return None

    # Zugehörige STG_00.arc im selben Stage-Ordner wie R00_00.arc suchen
    stage_dir = os.path.dirname(src_room_arc)
    stg_arc_src = os.path.join(stage_dir, "STG_00.arc")
    if not os.path.exists(stg_arc_src):
        return None

    temp_stg_dir = os.path.join(export_dir, "_temp_stg_extract")
    if os.path.exists(temp_stg_dir):
        shutil.rmtree(temp_stg_dir)

    subprocess.run(
        [get_tool_path("wszst"), "extract", stg_arc_src, "-d", temp_stg_dir, "--overwrite"],
        creationflags=0x08000000 if os.name == "nt" else 0,
        capture_output=True
    )

    stage_dzs_path = find_file_recursive(temp_stg_dir, "stage.dzs")
    if not stage_dzs_path:
        shutil.rmtree(temp_stg_dir, ignore_errors=True)
        return None

    with open(stage_dzs_path, "rb") as f:
        dzs = bytearray(f.read())

    if len(dzs) < 4:
        shutil.rmtree(temp_stg_dir, ignore_errors=True)
        return None

    chunk_count = struct.unpack(">I", dzs[0:4])[0]
    chunks = []
    for i in range(chunk_count):
        off = 4 + i * 12
        tag = dzs[off:off + 4].decode("ascii", errors="replace")
        cnt, c_off = struct.unpack(">II", dzs[off + 4:off + 12])
        chunks.append([tag, cnt, c_off])

    # Chunk-Nutzdaten anhand der physischen Offset-Reihenfolge ausschneiden
    sorted_by_off = sorted(range(len(chunks)), key=lambda idx: chunks[idx][2])
    chunk_payloads = {}
    for pos, idx in enumerate(sorted_by_off):
        start = chunks[idx][2]
        end = chunks[sorted_by_off[pos + 1]][2] if pos + 1 < len(sorted_by_off) else len(dzs)
        chunk_payloads[idx] = bytearray(dzs[start:end])

    # OBJG oder OBJA Chunk suchen
    obja_idx = next((idx for idx, c in enumerate(chunks) if c[0] in ("OBJG", "OBJA")), None)
    if obja_idx is None:
        shutil.rmtree(temp_stg_dir, ignore_errors=True)
        return None

    obja_data = chunk_payloads[obja_idx]
    existing_names = set()
    for i in range(chunks[obja_idx][1]):
        raw_name = obja_data[i * 8:(i + 1) * 8].split(b"\x00", 1)[0].decode("ascii", errors="ignore")
        existing_names.add(raw_name.lower())

    added = []
    for arch in sorted(needed_archives):
        if arch.lower() not in existing_names:
            obja_data += arch.encode("ascii")[:8].ljust(8, b"\x00")
            chunks[obja_idx][1] += 1
            added.append(arch)

    if not added:
        shutil.rmtree(temp_stg_dir, ignore_errors=True)
        return None

    # stage.dzs mit 4-Byte-Padding neu zusammensetzen
    header_len = 4 + len(chunks) * 12
    new_dzs = bytearray(header_len)
    struct.pack_into(">I", new_dzs, 0, len(chunks))

    for idx in sorted_by_off:
        while len(new_dzs) % 4 != 0:
            new_dzs += b"\xFF"
        chunks[idx][2] = len(new_dzs)
        new_dzs += chunk_payloads[idx]

    for i, (tag, cnt, c_off) in enumerate(chunks):
        struct.pack_into(">4sII", new_dzs, 4 + i * 12, tag.encode("ascii"), cnt, c_off)

    with open(stage_dzs_path, "wb") as f:
        f.write(new_dzs)

    # STG_00.arc neu packen & Yaz0-komprimieren
    stg_arc_out = os.path.join(export_dir, "STG_00.arc")
    if os.path.exists(stg_arc_out):
        os.remove(stg_arc_out)

    subprocess.run(
        [get_tool_path("wszst"), "create", temp_stg_dir, "-d", stg_arc_out, "--yaz0", "--overwrite"],
        creationflags=0x08000000 if os.name == "nt" else 0,
        capture_output=True
    )
    shutil.rmtree(temp_stg_dir, ignore_errors=True)

    print(f"[D2M] STG_00.arc automatisch erweitert um Objekt-Archive: {', '.join(added)}")
    return stg_arc_out if os.path.exists(stg_arc_out) else None



    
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
            if src_path and src_path.lower().endswith(".arc"):
                archive_id, _ = os.path.splitext(os.path.basename(src_path))
                archive_id = archive_id.lower()
            elif src_path and os.path.isdir(src_path):
                archive_id = os.path.basename(os.path.normpath(src_path)).lower()
            else:
                archive_id = "r00_00"
            out_dir = os.path.join(base_out_dir, archive_id)
        else:
            out_dir = base_out_dir

        for sub in ("bmdr", "dzr", "evt", "kcl", "plc"):
            os.makedirs(os.path.join(out_dir, sub), exist_ok=True)

        # Sicherstellen, dass kein Objekt im Edit-Mode steckt
        for o in bpy.context.scene.objects:
            if o.mode != 'OBJECT':
                bpy.context.view_layer.objects.active = o
                bpy.ops.object.mode_set(mode='OBJECT')

        # 1. Texturen aus dem Import-Ordner mitkopieren & model.bmd bauen
        src_base, _ = os.path.splitext(src_path)
        extract_dir = src_base + "_extracted" if os.path.isfile(src_path) else src_path
        orig_bmd = find_file_recursive(extract_dir, "model.bmd") or find_file_recursive(extract_dir, "model.bdl")
        bmd_out = os.path.join(out_dir, "bmdr", "model.bmd")
        col_vis = bpy.data.collections.get("Visual_Mesh")

        if context.scene.d2m_rebuild_bmd and col_vis and len(col_vis.objects) > 0:
            for o in bpy.context.scene.objects:
                o.select_set(False)

            vis_meshes = [o for o in col_vis.objects if o.type == 'MESH']
            if vis_meshes:
                for o in vis_meshes:
                    o.select_set(True)
                    if len(o.material_slots) == 0:
                        mat = bpy.data.materials.get("D2M_Default_Mat") or bpy.data.materials.new("D2M_Default_Mat")
                        if hasattr(mat, "use_nodes"):
                            mat.use_nodes = True
                        o.data.materials.append(mat)
                bpy.context.view_layer.objects.active = next(iter(vis_meshes))
                bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

                fbx_temp = os.path.join(out_dir, "bmdr", "temp_room.fbx")
                bpy.ops.export_scene.fbx(
                    filepath=fbx_temp,
                    use_selection=True,
                    use_active_collection=False,
                    global_scale=1.0,
                    apply_unit_scale=True,
                    axis_forward='-Z',
                    axis_up='Y',
                    mesh_smooth_type='FACE',
                    use_mesh_modifiers=True,
                    add_leaf_bones=False,
                    bake_anim=False
                )

                for o in bpy.context.scene.objects:
                    o.select_set(False)

                mat_json = find_file_recursive(extract_dir, "materials.json") or find_file_recursive(extract_dir, "model_materials.json")
                tex_headers = find_file_recursive(extract_dir, "tex_headers.json") or find_file_recursive(extract_dir, "model_tex_headers.json")
                cmd = [get_tool_path("superbmd"), fbx_temp, bmd_out, "--rotate"]
                if mat_json and os.path.exists(mat_json):
                    cmd += ["--mat", mat_json]
                if tex_headers and os.path.exists(tex_headers):
                    cmd += ["--texheader", tex_headers]

                subprocess.run(cmd, check=True)
                if os.path.exists(fbx_temp):
                    os.remove(fbx_temp)


        elif orig_bmd and os.path.exists(orig_bmd):
            shutil.copy2(orig_bmd, bmd_out)

        # 2. Kollisions-Mesh (room.kcl) bauen oder aus Original übernehmen
        orig_kcl = find_file_recursive(extract_dir, "room.kcl")
        kcl_out = os.path.join(out_dir, "kcl", "room.kcl")
        if not export_kcl_from_collection(kcl_out, orig_kcl):
            if orig_kcl and os.path.exists(orig_kcl):
                shutil.copy2(orig_kcl, kcl_out)

        # 3. Actors & Objekte (room.dzr) schreiben
        dzr_out = os.path.join(out_dir, "dzr", "room.dzr")
        export_dzr(dzr_out)

        # 4. Polygon-Codes (room.plc) aus Original kopieren
        plc_out = os.path.join(out_dir, "plc", "room.plc")
        orig_plc = find_file_recursive(extract_dir, "room.plc")
        if orig_plc and os.path.exists(orig_plc):
            shutil.copy2(orig_plc, plc_out)
        else:
            with open(plc_out, "wb") as f:
                f.write(b"\x00" * 32)


        # 4b. Original-Event-Ordner (evt) beibehalten / kopieren
        orig_evt_dir = os.path.join(os.path.dirname(orig_bmd), "..", "evt") if orig_bmd else os.path.join(extract_dir, "evt")
        orig_evt_dir = os.path.normpath(orig_evt_dir)
        dst_evt_dir = os.path.join(out_dir, "evt")
        if os.path.exists(orig_evt_dir):
            if os.path.exists(dst_evt_dir):
                shutil.rmtree(dst_evt_dir)
            shutil.copytree(orig_evt_dir, dst_evt_dir)

         # 5. Optional: Wenn Kontrollhäkchen aktiv -> automatisch zu Yaz0-.ARC packen
        if context.scene.d2m_pack_arc:
            from io import BytesIO
            from gclib.rarc import RARC

            raw_bytes = b""
            if os.path.isfile(src_path) and src_path.lower().endswith(".arc"):
                with open(src_path, "rb") as af:
                    raw_bytes = af.read()
                if raw_bytes[:4] != b"RARC":
                    tmp_in_rarc = os.path.join(out_dir, "_temp_src.rarc")
                    subprocess.run(
                        [get_tool_path("wszst"), "decompress", src_path, "-d", tmp_in_rarc, "--overwrite"],
                        check=True
                    )
                    with open(tmp_in_rarc, "rb") as rf_dec:
                        raw_bytes = rf_dec.read()
                    if os.path.exists(tmp_in_rarc):
                        os.remove(tmp_in_rarc)

            if raw_bytes[:4] == b"RARC":
                # Originales GameCube-RARC-Archiv gezielt aktualisieren
                rarc = RARC(BytesIO(raw_bytes))
                for sub in ("bmdr", "dzr", "kcl", "plc"):
                    src_sub = os.path.join(out_dir, sub)
                    if os.path.exists(src_sub):
                        for fn in os.listdir(src_sub):
                            if fn.lower().endswith((".bmd", ".kcl", ".dzr", ".plc")):
                                with open(os.path.join(src_sub, fn), "rb") as rf:
                                    new_bytes = rf.read()
                                for entry in rarc.file_entries:
                                    if not entry.is_dir and entry.name.lower() == fn.lower():
                                        entry.data = BytesIO(new_bytes)
                arc_name = os.path.basename(src_path)
            else:
                # 1. Prüfen, ob die passende Original-.arc im Studio-'Original'-Ordner liegt
                stage_name, room_name = infer_stage_and_room(src_path)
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
                    with open(orig_arc_found, "rb") as af:
                        orig_bytes = af.read()
                    if orig_bytes[:4] != b"RARC":
                        tmp_in_rarc = os.path.join(out_dir, "_temp_src.rarc")
                        subprocess.run(
                            [get_tool_path("wszst"), "decompress", orig_arc_found, "-d", tmp_in_rarc, "--overwrite"],
                            check=True
                        )
                        with open(tmp_in_rarc, "rb") as rf_dec:
                            orig_bytes = rf_dec.read()
                        if os.path.exists(tmp_in_rarc):
                            os.remove(tmp_in_rarc)

                    rarc = RARC(BytesIO(orig_bytes))
                    for sub in ("bmdr", "dzr", "kcl", "plc"):
                        src_sub = os.path.join(out_dir, sub)
                        if os.path.exists(src_sub):
                            for fn in os.listdir(src_sub):
                                if fn.lower().endswith((".bmd", ".kcl", ".dzr", ".plc")):
                                    with open(os.path.join(src_sub, fn), "rb") as rf:
                                        new_bytes = rf.read()
                                    for entry in rarc.file_entries:
                                        if not entry.is_dir and entry.name.lower() == fn.lower():
                                            entry.data = BytesIO(new_bytes)
                else:
                    # 2. Fallback: Neues RARC-Archiv über root_node aufbauen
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


 
                _, room_name = infer_stage_and_room(src_path)
                arc_name = f"{room_name or 'room'}.arc"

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
        
def resolve_unpacked_room_dir(src_path):
    """Gibt das Raum-Basisverzeichnis zurück, wenn src_path ein ungepackter Ordner oder eine lose Raumdatei ist."""
    if os.path.isdir(src_path):
        return src_path
    if os.path.isfile(src_path) and src_path.lower().endswith((".dzr", ".bmd", ".kcl")):
        parent = os.path.dirname(src_path)
        if os.path.basename(parent).lower() in ("dzr", "bmdr", "kcl", "plc"):
            return os.path.dirname(parent)
        return parent
    return ""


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
        for prop_id, prop_def in bpy.types.Scene.bl_rna.properties.items():
            if (
                prop_id.startswith("d2m_")
                and prop_def.type == 'STRING'
                and prop_def.subtype == 'FILE_PATH'
                and not any(k in prop_id for k in ("wszst", "superbmd", "export"))
            ):
                setattr(context.scene, prop_id, chosen)
                break
        self.report(
            {'INFO'},
            tr_fmt("msg_unpacked_selected", "Ungepackter Raum-Ordner gewählt: {path}", scene=context.scene, path=chosen)
        )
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

        # 0. Tool-Pfade & Setup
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

        # 1. Raum Importieren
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

        # 2. Actor & Trigger Hinzufügen
        box_act = layout.box()
        box_act.label(text=tr("sec_actors", "2. Actor & Trigger Hinzufügen", scene=scene), icon="OBJECT_DATA")
        box_act.prop(scene, "d2m_actor_preset", text=tr("lbl_preset", "Vorlage", scene=scene))
        box_act.operator(
            "d2m.add_actor",
            text=tr("btn_add_actor", "Actor platzieren", scene=scene),
            icon="ADD"
        )

        # 3. Raumübergänge (SCLS Exits)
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

        # 4. Raum Exportieren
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

        # 5. Dusklight Mod-Overlay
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


def detect_active_mod_dir():
    """Ermittelt den aktiven Mod-Ordner über --mod-dir oder automatisch aus studio/config.json."""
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
                data = json.load(f)
            mod_dir = data.get("Mod", "").strip()
            if mod_dir and os.path.isdir(mod_dir):
                return mod_dir
        except Exception:
            pass
    return ""


def infer_stage_and_room(src_path):
    """Leitet Stage-Name (z. B. R_SP01) und Raum-Name (z. B. R04_00) aus dem Quellpfad ab."""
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

        # 1. Regulären Export ausführen (erzeugt bmdr/, dzr/, kcl/ und ggf. .arc im Export-Ordner)
        old_pack = getattr(context.scene, "d2m_pack_arc", True)
        unpacked_mode = getattr(context.scene, "d2m_overlay_unpacked", False)
        if hasattr(context.scene, "d2m_pack_arc"):
            context.scene.d2m_pack_arc = not unpacked_mode

        res = bpy.ops.d2m.export_room()
        if hasattr(context.scene, "d2m_pack_arc"):
            context.scene.d2m_pack_arc = old_pack
        if res != {'FINISHED'}:
            return res

        out_dir = bpy.path.abspath(context.scene.d2m_export_dir)
        overlay_stage_dir = os.path.join(mod_dir, "overlay", "res", "Stage", stage_name)
        os.makedirs(overlay_stage_dir, exist_ok=True)

        if unpacked_mode:
            # Ungepackten Raum-Ordner (<Mod>/overlay/res/Stage/<Stage>/<Room>/) schreiben
            target_room_dir = os.path.join(overlay_stage_dir, room_name)
            os.makedirs(target_room_dir, exist_ok=True)
            for sub in ("bmdr", "dzr", "kcl", "plc"):
                src_sub = os.path.join(out_dir, sub)
                if os.path.exists(src_sub):
                    dst_sub = os.path.join(target_room_dir, sub)
                    if os.path.exists(dst_sub):
                        shutil.rmtree(dst_sub)
                    shutil.copytree(src_sub, dst_sub)
            self.report({'INFO'}, f"Ungepackt ins Mod-Overlay exportiert: {target_room_dir}")
        else:
            # Gepackte .arc-Datei (<Mod>/overlay/res/Stage/<Stage>/<Room>.arc) kopieren
            arc_file = os.path.join(out_dir, f"{room_name}.arc")
            if not os.path.exists(arc_file):
                self.report({'ERROR'}, f"Erzeugte .arc nicht gefunden: {arc_file}")
                return {'CANCELLED'}
            dst_arc = os.path.join(overlay_stage_dir, f"{room_name}.arc")
            shutil.copy2(arc_file, dst_arc)
            self.report({'INFO'}, f"Ins Mod-Overlay exportiert: {dst_arc}")

        return {'FINISHED'}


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
    saved_paths = load_tool_paths()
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
    # Exakten bl_category-Namen direkt aus den registrierten Panel-Klassen lesen
    category_name = "Dusk2Moon"
    for cls in globals().get("classes", ()):
        if issubclass(cls, bpy.types.Panel) and getattr(cls, "bl_category", ""):
            category_name = cls.bl_category
            break

    wm = getattr(bpy.context, "window_manager", None)
    if not wm:
        return

    # Schritt 1: Seitenleiste öffnen und Neuzeichnen anstoßen
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                for space in area.spaces:
                    if space.type == 'VIEW_3D':
                        space.show_region_ui = True
                area.tag_redraw()

    # Schritt 2: Kurz danach (nach dem ersten Zeichnen der Tabs) den Reiter aktivieren
    def _activate_tab():
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'VIEW_3D':
                    for region in area.regions:
                        if region.type == 'UI':
                            try:
                                region.active_panel_category = category_name
                            except Exception as exc:
                                print(f"[D2M] Tab-Wechsel Hinweis ({category_name}): {exc}")
                    area.tag_redraw()
        return None

    bpy.app.timers.register(_activate_tab, first_interval=0.15)


if __name__ == "__main__":
    register()
    print("[D2M] Addon registriert. sys.argv =", sys.argv)
    bpy.app.timers.register(open_d2m_sidebar, first_interval=0.3)

    if "--" in sys.argv:
        extra_args = sys.argv[sys.argv.index("--") + 1:]
        if "--arc" in extra_args:
            arc_idx = extra_args.index("--arc") + 1
            if arc_idx < len(extra_args):
                passed_file = extra_args[arc_idx]
                print("[D2M] Übergebene Datei:", passed_file)

                if passed_file.lower().endswith((".fbx", ".obj", ".dae", ".blend")):
                    def _import_custom_model():
                        open_d2m_sidebar()
                        _, ext = os.path.splitext(passed_file)
                        ext = ext.lower()
                        if ext == ".fbx":
                            bpy.ops.import_scene.fbx(filepath=passed_file)
                        elif ext == ".obj":
                            bpy.ops.wm.obj_import(filepath=passed_file)
                        elif ext == ".dae":
                            bpy.ops.wm.collada_import(filepath=passed_file)
                        elif ext == ".blend":
                            with bpy.data.libraries.load(passed_file, link=False) as (data_from, data_to):
                                data_to.objects = data_from.objects
                            for obj in data_to.objects:
                                if obj is not None:
                                    bpy.context.collection.objects.link(obj)
                        return None

                    bpy.app.timers.register(_import_custom_model, first_interval=0.5)
                else:
                    for prop_id, prop_def in bpy.types.Scene.bl_rna.properties.items():
                        if (
                            prop_id.startswith("d2m_")
                            and prop_def.type == 'STRING'
                            and prop_def.subtype == 'FILE_PATH'
                            and not any(k in prop_id for k in ("wszst", "superbmd", "export"))
                        ):
                            setattr(bpy.context.scene, prop_id, passed_file)
                            print(f"[D2M] {prop_id} = {passed_file}")
                            break

                    def _auto_import():
                        if hasattr(bpy.ops, "d2m") and hasattr(bpy.ops.d2m, "import_room"):
                            print("[D2M] Starte Auto-Import: bpy.ops.d2m.import_room()")
                            bpy.ops.d2m.import_room()
                        return None

                    bpy.app.timers.register(_auto_import, first_interval=0.5)


