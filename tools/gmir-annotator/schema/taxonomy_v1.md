# Taxonomy v1

Version: `ai4m.taxonomy.v1`  
Status: frozen for Phase 1 review  
Source: legacy `schema.json` plus P0/P1 audit findings

## Principles

- Keep legacy enum ids when they are already used by data or UI.
- Do not treat `unknown` as a completed annotation; it is a valid value only when the field is not inferable.
- VLM values are suggestions. They must be stored separately from human-reviewed values.
- Every reviewed module must carry `review_status`, `reviewer_id`, `reviewed_at`, `source_version`, and `schema_version`.
- A case-level status cannot be inferred from the presence of files. It must be derived from gate checks.

## Fixes From Legacy Schema

- Replace overlapping `body_type.bust_waist_difference_cm` buckets:
  - legacy: `0-6`, `7-11`, `12-16`, `17-22`, `19-24`, `unknown`
  - v1: `0-6`, `7-11`, `12-16`, `17-18`, `19-24`, `unknown`
- Normalize silhouette spelling:
  - keep legacy alias `oversize`
  - canonical v1 value: `oversized`
- Add explicit review statuses for all semantic modules:
  - `draft`, `vlm_suggested`, `human_reviewing`, `approved`, `rejected`, `needs_clarification`
- Add confidence and evidence fields to every VLM suggestion:
  - `confidence`: number from 0 to 1
  - `evidence`: short text or localized image/DXF reference
  - `model`, `prompt_version`, `schema_version`, `input_hash`

## Semantic Modules

Required modules for a production case:

- `sample`
- `scene`
- `visual_style`
- `body_culture`
- `body_type`
- `silhouette`
- `pattern`
- `fabric`
- `craft`
- `manufacturing`

Each module has two parallel records:

- `suggestion`: output from VLM/rules/import, never final
- `human_annotation`: reviewer-approved values, final for downstream use

## Key Enum Sets

### Sample

- `collector`: `A`, `B`, `C`, `unknown`
- `collection_channel`: `knit`, `woven`, `sample_reverse_dxf`, `mixed`, `unknown`
- `category`: `tshirt`, `polo`, `shirt`, `blouse`, `hoodie`, `other`
- `target_gender`: `male`, `female`, `unisex`, `unknown`
- `size_group`: `single_size`, `multi_size`, `unknown`
- `source`: `factory`, `cad_archive`, `web_reference`, `manual_collection`, `other`

### Scene And Style

- `scene.usage`: `workplace`, `casual`, `fashion`, `sports`
- `visual_style.style_tags`: `basic`, `minimal`, `conservative`, `casual`, `unisex`, `quiet_luxury`, `sporty`, `athleisure`, `streetwear`, `preppy`, `business`, `commuter`, `workwear`, `outdoor`, `elegant`, `romantic`, `sweet`, `hot_girl`, `retro`, `vintage_washed`, `y2k`, `artistic`, `avant_garde`, `niche`, `oriental`, `punk`

### Body Culture And Body Type

- `coverage`: `high`, `medium`, `low`, `unknown`
- `fit`: `tight`, `fitted`, `regular`, `relaxed`, `oversized`, `unknown`
- `activity`: `low`, `medium`, `high`, `unknown`
- `visual_focus`: `upper_body`, `waist`, `shoulder`, `chest`, `neckline`, `none`, `unknown`
- `body_preference`: `show_curve`, `hide_curve`, `neutral`, `unknown`
- `fabric_skin_friendliness`: `soft`, `structured`, `rough`, `unknown`
- `general_shape`: `full`, `healthy`, `slender`, `unknown`
- `sex_system`: `male`, `female`, `unisex`, `unknown`
- `male_shape` / `female_shape`: `Y`, `A`, `B`, `C`, `unknown`
- `bust_waist_difference_cm`: `0-6`, `7-11`, `12-16`, `17-18`, `19-24`, `unknown`

### Silhouette And Pattern

- `silhouette.shape`: `X`, `H`, `A`, `T`, `O`, `oversized`, `unknown`
- `collar_family`: `shirt_collar`, `tshirt_collar`, `stand_collar`, `none`, `other`
- `shirt_collar`: `point_collar`, `stand_collar`, `round_collar`, `ruffle_collar`, `other`
- `tshirt_collar`: `crew_neck`, `v_neck`, `polo_collar`, `square_neck`, `boat_neck`, `other`
- `sleeve_family`: `shirt_sleeve`, `tshirt_sleeve`, `sleeveless`, `raglan`, `drop_shoulder`, `other`
- `shirt_cuff`: `double_layer_fold_cuff`, `single_fold_cuff`, `cuff_with_placket`, `none`, `other`
- `tshirt_cuff`: `binding_cuff`, `plain_cuff`, `rib_cuff`, `none`, `other`
- `front_panel`: `no_placket`, `concealed_front_placket`, `exposed_front_placket`, `chest_placket`, `other`
- `back_panel`: `with_yoke`, `without_yoke`, `with_back_pleat`, `without_back_pleat`, `other`
- `placket`: `visible_placket`, `hidden_placket`, `none`, `other`
- `sleeve_piece`: `one_piece_sleeve`, `two_piece_sleeve`, `straight_sleeve`, `curved_sleeve`, `lantern_sleeve`, `other`
- `hem`: `straight`, `curved`, `split`, `ribbed`, `other`

### Fabric And Craft

- `fabric.base_comfort`: `cotton_like`, `unknown`
- `fabric.sports_function`: `dri_fit`, `full_cotton`, `cotton_blend`, `warm`, `unknown`
- `fabric.structure`: `polyester_blend`, `structured_woven`, `unknown`
- `fabric.drape`: `modal`, `lyocell`, `viscose`, `silk_like`, `other`
- `fabric.lightness`: `lightweight`, `medium`, `heavy`, `unknown`
- `fabric.elasticity`: `low`, `medium`, `high`, `unknown`
- `fabric.wrinkle_resistance`: `low`, `medium`, `high`, `unknown`
- `craft.processes`: `pleating`, `printing`, `embroidery`, `brushing`, `binding`, `tie_dye`, `washing`, `laser_cut`, `other`

### CAD Line Semantics

- `line_type`: `unknown`, `outer_contour`, `seam_allowance`, `internal_structure`, `dart`, `pleat`, `grainline`, `notch`, `fold_line`, `text`, `auxiliary`, `buttonhole`
- `edge_semantic`: `unknown`, `center_front`, `center_back`, `shoulder`, `side_seam`, `neckline`, `armhole`, `hem`, `sleeve_cap`, `underarm`, `cuff_edge`, `placket_edge`
- `piece_role`: `unknown`, `front_body`, `back_body`, `sleeve`, `collar`, `cuff`, `placket`, `yoke`, `pocket`, `binding`, `facing`, `hem_band`

## Acceptance Rule

A semantic module is complete only when:

- all required fields are present;
- all enum values are in taxonomy v1;
- reviewer status is `approved`;
- reviewer metadata exists;
- VLM suggestion and human final values are not conflated.

