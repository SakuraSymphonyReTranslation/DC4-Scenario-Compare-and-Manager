Scenario Compare and Manager
============================

Location:
H:\Games\D.C.4 Da Capo 4 Plus Harmony\indo json\Scenario Compare and manager

Purpose:
- Compare scenario titles side-by-side.
- Detect titles still Japanese-only in 18+ JSON.
- Manage/edit Indonesian translation for missing entries.
- Save back into:
  H:\Games\D.C.4 Da Capo 4 Plus Harmony\indo json\18+ json

Default folders used by the app:
- 18+ Target JSON:
  ...\indo json\18+ json
- JP Base JSON (all-age):
  ...\DC4Patch a\DC4Patch a\dc4_sce\json_output
- ID Reference JSON:
  ...\DC4Patch a\DC4Patch a\dc4_sce\json_patched

How to run:
1) Double-click run_scenario_compare_manager.bat
2) Review entries:
   - Left table: File, index, status, Japanese, current Indonesian, reference Indonesian
   - Right panel: side-by-side Japanese and Indonesian editor
3) Use "Auto-fill Missing" to fill from all-age reference.
4) Edit remaining missing entries manually.
5) Click "Save To 18+ JSON"

Save mode:
- jp_id   : @s◆Japanese / Indonesian◆
- id_only : @s◆Indonesian◆ (fallback Japanese if empty)
- jp_only : @s◆Japanese◆

Safety:
- App auto-creates backup before each save in:
  ...\Scenario Compare and manager\backups\<timestamp>\

Helpful actions:
- Missing only checkbox
- Search filter
- Next Missing / Prev Missing
- Export Missing Report
- Clean Selected ID (remove JP and slash chain from editable field)
- Clean All IDs (bulk cleanup)

Important:
- In save mode `id_only`, output is sanitized to Indonesian-only text.
- Example:
  Input editable: `Aku Telah Mendapat Pencerahan / 我悟りたる / Aku Telah Mencapai Pencerahan`
  Saved `id_only`: `@s◆Aku Telah Mencapai Pencerahan◆`
