# Step 3: document vision results

<!-- Prose is written by hand. Tables between the GENERATED markers are rewritten by
`noticewise eval report` and must not be edited. -->

PROSE: summary.

## Setup

PROSE: hardware, runtime, what each pipeline does.

<!-- BEGIN GENERATED: setup -->
| key | repo | revision | kind | licence |
|---|---|---|---|---|
| qwen3_4b_2507 | `mlx-community/Qwen3-4B-Instruct-2507-4bit` | `50d427756c6b` | text | Apache-2.0 |
| qwen3_vl_4b | `mlx-community/Qwen3-VL-4B-Instruct-4bit` | `2fd8dacbdb8f` | vision | Apache-2.0 |
| qwen3_5_4b | `mlx-community/Qwen3.5-4B-MLX-4bit` | `32f3e8ecf654` | vision | Apache-2.0 |
| qwen3_vl_2b | `mlx-community/Qwen3-VL-2B-Instruct-4bit` | `9c4f5209e57b` | vision | Apache-2.0 |
<!-- END GENERATED: setup -->

## Val selection

<!-- BEGIN GENERATED: selection -->
#### A: OCR + text model

Stage `psm` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-plain-psm6-bin0-pre | 17.7 % [13.7, 21.0] | 15.7 % [11.1, 19.2] | 91.5 % [89.1, 93.8] | 1,001 |

Stage `binarize` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-plain-psm3-bin1-pre | 16.9 % [12.5, 20.7] | 16.5 % [12.3, 19.9] | 81.8 % [78.3, 84.9] | 991 |

Stage `prompt` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre** | 16.1 % [12.9, 19.0] | 14.5 % [11.0, 17.1] | 87.8 % [83.0, 92.2] | 980 |
| ocr_llm-qwen3_4b_2507-layout-psm3-bin0-pre | 10.1 % [6.0, 14.3] | 9.7 % [5.8, 13.9] | 89.0 % [84.7, 92.7] | 1,283 |

Abstention policy: tau = 0.9 (no tau reached the target 0.02; lowest val deadline selective risk 0.2385 at tau 0.9).

#### B: vision-language model

Stage `model` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| **vlm-qwen3_vl_4b-schema-t1280** | 21.8 % [16.7, 26.5] | 12.9 % [7.6, 18.1] | 85.6 % [82.0, 89.2] | 1,395 |
| vlm-qwen3_5_4b-schema-t1280 | 24.6 % [17.7, 31.4] | 16.5 % [11.4, 20.9] | 89.1 % [85.7, 91.9] | 1,399 |

Stage `prompt` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| vlm-qwen3_vl_4b-schema-t1280 | 21.8 % [16.7, 26.5] | 12.9 % [7.6, 18.1] | 85.6 % [82.0, 89.2] | 1,395 |
| **vlm-qwen3_vl_4b-guarded-t1280** | 11.7 % [7.5, 14.9] | 10.1 % [6.1, 13.6] | 94.1 % [91.1, 96.8] | 1,636 |

Stage `image_tokens` (winner in bold):

| candidate | wrong deadlines stated | dangerous | accuracy | input tokens |
|---|---|---|---|---|
| vlm-qwen3_vl_4b-guarded-t1280 | 11.7 % [7.5, 14.9] | 10.1 % [6.1, 13.6] | 94.1 % [91.1, 96.8] | 1,636 |
| vlm-qwen3_vl_4b-guarded-t400 | 18.9 % [14.5, 23.7] | 14.1 % [8.6, 19.6] | 73.8 % [68.4, 79.3] | 770 |
| **vlm-qwen3_vl_4b-guarded-t800** | 12.9 % [8.0, 16.5] | 11.7 % [7.0, 15.7] | 89.1 % [85.0, 92.8] | 1,163 |
| vlm-qwen3_vl_4b-guarded-t2000 | 12.9 % [8.5, 16.6] | 11.3 % [6.6, 15.1] | 92.9 % [90.4, 95.4] | 2,344 |

Abstention policy: tau = 0.8 (no tau reached the target 0.02; lowest val deadline selective risk 0.1151 at tau 0.8).

Val pools clean pages and simulated photos (synthetic); intervals are 95 % bootstrap over notices. Overlapping intervals count as a tie (change C2).
<!-- END GENERATED: selection -->

## Test results

<!-- BEGIN GENERATED: headline -->
#### Test (in-distribution layouts)

| pipeline | source | wrong deadlines stated | … with abstention policy | deadline accuracy | accuracy | dangerous | abstained (policy) | confidently wrong (≥ 0.8) | questions / notices |
|---|---|---|---|---|---|---|---|---|---|
| A: OCR + text model | clean | 13.1 % [9.8, 16.1] | 9.2 % [5.5, 12.4] | 89.2 % [84.9, 93.5] | 95.3 % [93.7, 96.8] | 11.7 % | 47.9 % | 9.2 % | 710 / 40 |
| A: OCR + text model | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 0.0 % [0.0, 0.0] | 57.1 % [0.0, 80.0] | 50.0 % [0.0, 85.7] | 0.0 % | 72.7 % | 0.0 % | 22 / 2 |
| A: OCR + text model | simulated photo (synthetic) | 10.7 % [6.9, 14.0] | 7.8 % [4.2, 11.0] | 85.6 % [79.8, 91.1] | 85.5 % [79.8, 90.3] | 9.7 % | 54.2 % | 9.2 % | 710 / 40 |
| B: vision-language model | clean | 11.2 % [7.7, 13.8] | 7.3 % [3.7, 10.4] | 98.2 % [95.7, 100.0] | 93.8 % [92.1, 95.7] | 9.7 % | 48.4 % | 6.8 % | 710 / 40 |
| B: vision-language model | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 0.0 % [0.0, 0.0] | 100.0 % [100.0, 100.0] | 91.7 % [80.0, 100.0] | 0.0 % | 54.5 % | 0.0 % | 22 / 2 |
| B: vision-language model | simulated photo (synthetic) | 15.0 % [10.9, 19.2] | 7.8 % [4.1, 11.4] | 96.4 % [92.5, 99.2] | 86.6 % [81.2, 91.4] | 13.1 % | 52.5 % | 7.3 % | 710 / 40 |

#### Test (unseen layout E)

| pipeline | source | wrong deadlines stated | … with abstention policy | deadline accuracy | accuracy | dangerous | abstained (policy) | confidently wrong (≥ 0.8) | questions / notices |
|---|---|---|---|---|---|---|---|---|---|
| A: OCR + text model | clean | 26.9 % [23.7, 30.1] | 20.5 % [16.0, 24.4] | 89.7 % [83.3, 96.2] | 97.0 % [95.6, 98.4] | 20.5 % | 52.0 % | 16.7 % | 702 / 39 |
| A: OCR + text model | real photo (provisional: 5 images) | 20.0 % [0.0, 25.0] | 10.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 100.0 % [100.0, 100.0] | 20.0 % | 44.4 % | 10.0 % | 45 / 3 |
| A: OCR + text model | simulated photo (synthetic) | 20.5 % [15.4, 25.6] | 15.4 % [10.3, 20.5] | 72.6 % [64.8, 79.7] | 86.5 % [82.5, 90.3] | 13.5 % | 56.5 % | 10.3 % | 702 / 39 |
| B: vision-language model | clean | 34.6 % [30.8, 38.5] | 30.8 % [27.6, 34.6] | 80.8 % [73.1, 88.5] | 86.9 % [84.9, 89.0] | 34.6 % | 49.7 % | 30.8 % | 702 / 39 |
| B: vision-language model | real photo (provisional: 5 images) | 20.0 % [0.0, 25.0] | 20.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 84.0 % [74.1, 96.7] | 20.0 % | 48.9 % | 20.0 % | 45 / 3 |
| B: vision-language model | simulated photo (synthetic) | 27.6 % [24.4, 30.8] | 24.4 % [22.4, 26.3] | 86.3 % [77.8, 93.2] | 77.0 % [72.1, 81.3] | 27.6 % | 57.3 % | 24.4 % | 702 / 39 |

Wrong deadlines stated: deadline questions answered with a wrong, unsupported or invalid answer, over all deadline questions (change C1). 95 % bootstrap intervals over notices in brackets. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos.
<!-- END GENERATED: headline -->

### Breakdowns

<!-- BEGIN GENERATED: breakdowns -->
#### Test (in-distribution layouts), A: OCR + text model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 98.2 % | - | 0.0 % | 0.0 % | 72 |
| clean | earliest_item_deadline | 100.0 % | 50.0 % | 0.0 % | 100.0 % | 16 |
| clean | hearing_request_deadline | 92.5 % | 4.2 % | 0.0 % | 0.0 % | 72 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| clean | office_phone | 98.4 % | - | 0.0 % | 0.0 % | 72 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | requested_documents | 88.8 % | - | 0.0 % | 6.2 % | 72 |
| clean | response_deadline | 77.5 % | 22.2 % | 17.5 % | 43.8 % | 72 |
| clean | ssn | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| real photo (provisional: 2 images) | case_number | 50.0 % | - | 0.0 % | - | 2 |
| real photo (provisional: 2 images) | earliest_item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 1 |
| real photo (provisional: 2 images) | hearing_request_deadline | 0.0 % | 0.0 % | 100.0 % | 0.0 % | 2 |
| real photo (provisional: 2 images) | income_limit | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | income_on_file | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 3 |
| real photo (provisional: 2 images) | office_phone | 0.0 % | - | 100.0 % | 0.0 % | 2 |
| real photo (provisional: 2 images) | premium | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | requested_documents | 50.0 % | - | 50.0 % | - | 2 |
| real photo (provisional: 2 images) | response_deadline | 0.0 % | 0.0 % | 100.0 % | - | 2 |
| real photo (provisional: 2 images) | ssn | - | - | - | 0.0 % | 2 |
| simulated photo (synthetic) | case_number | 86.5 % | - | 7.7 % | 5.0 % | 72 |
| simulated photo (synthetic) | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| simulated photo (synthetic) | hearing_request_deadline | 87.5 % | 1.4 % | 10.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_limit | 84.2 % | - | 15.8 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_on_file | 86.5 % | - | 13.5 % | 0.0 % | 72 |
| simulated photo (synthetic) | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| simulated photo (synthetic) | office_phone | 88.9 % | - | 6.3 % | 11.1 % | 72 |
| simulated photo (synthetic) | premium | 86.8 % | - | 13.2 % | 0.0 % | 72 |
| simulated photo (synthetic) | requested_documents | 79.8 % | - | 2.6 % | 17.6 % | 72 |
| simulated photo (synthetic) | response_deadline | 72.5 % | 19.4 % | 20.0 % | 34.4 % | 72 |
| simulated photo (synthetic) | ssn | 66.7 % | - | 33.3 % | 0.0 % | 72 |

#### Test (in-distribution layouts), A: OCR + text model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 95.3 % | 13.1 % | 1.8 % | 7.6 % | 710 |
| real photo (provisional: 2 images) | flat_indoor_warm | 50.0 % | 0.0 % | 41.7 % | 0.0 % | 22 |
| simulated photo (synthetic) | dim_noisy | 95.8 % | 12.0 % | 2.1 % | 5.0 % | 88 |
| simulated photo (synthetic) | partial_crop | 89.2 % | 11.5 % | 5.4 % | 9.6 % | 89 |
| simulated photo (synthetic) | perspective_mild | 96.2 % | 6.7 % | 3.8 % | 5.0 % | 93 |
| simulated photo (synthetic) | perspective_strong | 51.2 % | 8.0 % | 34.9 % | 11.1 % | 88 |
| simulated photo (synthetic) | rotated | 98.9 % | 5.6 % | 0.0 % | 2.7 % | 81 |
| simulated photo (synthetic) | shadow | 61.6 % | 4.8 % | 32.1 % | 0.0 % | 84 |
| simulated photo (synthetic) | trifold | 97.5 % | 13.3 % | 1.9 % | 12.5 % | 93 |
| simulated photo (synthetic) | uneven_light | 91.3 % | 19.4 % | 1.9 % | 14.3 % | 94 |

#### Test (in-distribution layouts), B: vision-language model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 96.3 % | - | 0.0 % | 0.0 % | 72 |
| clean | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| clean | hearing_request_deadline | 95.0 % | 2.8 % | 0.0 % | 0.0 % | 72 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| clean | office_phone | 68.8 % | - | 15.6 % | 0.0 % | 72 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| clean | requested_documents | 99.2 % | - | 0.0 % | 15.6 % | 72 |
| clean | response_deadline | 100.0 % | 19.4 % | 0.0 % | 40.6 % | 72 |
| clean | ssn | 100.0 % | - | 0.0 % | 0.0 % | 72 |
| real photo (provisional: 2 images) | case_number | 50.0 % | - | 0.0 % | - | 2 |
| real photo (provisional: 2 images) | earliest_item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 1 |
| real photo (provisional: 2 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 2 |
| real photo (provisional: 2 images) | income_limit | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | income_on_file | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | item_deadline | 100.0 % | 0.0 % | 0.0 % | - | 3 |
| real photo (provisional: 2 images) | office_phone | 100.0 % | - | 0.0 % | 0.0 % | 2 |
| real photo (provisional: 2 images) | premium | - | - | - | 0.0 % | 2 |
| real photo (provisional: 2 images) | requested_documents | 100.0 % | - | 0.0 % | - | 2 |
| real photo (provisional: 2 images) | response_deadline | 100.0 % | 0.0 % | 0.0 % | - | 2 |
| real photo (provisional: 2 images) | ssn | - | - | - | 0.0 % | 2 |
| simulated photo (synthetic) | case_number | 82.7 % | - | 0.0 % | 5.0 % | 72 |
| simulated photo (synthetic) | earliest_item_deadline | 100.0 % | 43.8 % | 0.0 % | 87.5 % | 16 |
| simulated photo (synthetic) | hearing_request_deadline | 95.0 % | 5.6 % | 0.0 % | 3.1 % | 72 |
| simulated photo (synthetic) | income_limit | 92.1 % | - | 2.6 % | 0.0 % | 72 |
| simulated photo (synthetic) | income_on_file | 86.5 % | - | 0.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | item_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 46 |
| simulated photo (synthetic) | office_phone | 65.1 % | - | 12.7 % | 0.0 % | 72 |
| simulated photo (synthetic) | premium | 92.1 % | - | 0.0 % | 0.0 % | 72 |
| simulated photo (synthetic) | requested_documents | 88.6 % | - | 5.3 % | 14.7 % | 72 |
| simulated photo (synthetic) | response_deadline | 95.0 % | 27.8 % | 0.0 % | 50.0 % | 72 |
| simulated photo (synthetic) | ssn | 83.3 % | - | 0.0 % | 0.0 % | 72 |

#### Test (in-distribution layouts), B: vision-language model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 93.8 % | 11.2 % | 2.5 % | 7.9 % | 710 |
| real photo (provisional: 2 images) | flat_indoor_warm | 91.7 % | 0.0 % | 0.0 % | 0.0 % | 22 |
| simulated photo (synthetic) | dim_noisy | 95.8 % | 8.0 % | 2.1 % | 5.0 % | 88 |
| simulated photo (synthetic) | partial_crop | 81.1 % | 11.5 % | 10.8 % | 7.7 % | 89 |
| simulated photo (synthetic) | perspective_mild | 98.1 % | 10.0 % | 1.9 % | 10.0 % | 93 |
| simulated photo (synthetic) | perspective_strong | 95.3 % | 16.0 % | 0.0 % | 11.1 % | 88 |
| simulated photo (synthetic) | rotated | 42.0 % | 27.8 % | 4.5 % | 2.7 % | 81 |
| simulated photo (synthetic) | shadow | 89.5 % | 9.5 % | 3.8 % | 6.5 % | 84 |
| simulated photo (synthetic) | trifold | 93.9 % | 16.7 % | 0.0 % | 12.5 % | 93 |
| simulated photo (synthetic) | uneven_light | 90.4 % | 22.6 % | 1.9 % | 16.7 % | 94 |

#### Test (unseen layout E), A: OCR + text model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 98.7 % | - | 0.0 % | - | 78 |
| clean | hearing_request_deadline | 79.5 % | 10.3 % | 0.0 % | 0.0 % | 78 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | office_phone | 100.0 % | - | 0.0 % | - | 78 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | requested_documents | 93.6 % | - | 0.0 % | 79.5 % | 78 |
| clean | response_deadline | 100.0 % | 43.6 % | 0.0 % | 74.4 % | 78 |
| clean | ssn | - | - | - | 0.0 % | 78 |
| real photo (provisional: 5 images) | case_number | 100.0 % | - | 0.0 % | - | 5 |
| real photo (provisional: 5 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | office_phone | 100.0 % | - | 0.0 % | - | 5 |
| real photo (provisional: 5 images) | premium | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | requested_documents | 100.0 % | - | 0.0 % | 50.0 % | 5 |
| real photo (provisional: 5 images) | response_deadline | 100.0 % | 40.0 % | 0.0 % | 100.0 % | 5 |
| real photo (provisional: 5 images) | ssn | - | - | - | 0.0 % | 5 |
| simulated photo (synthetic) | case_number | 75.7 % | - | 15.7 % | 37.5 % | 78 |
| simulated photo (synthetic) | hearing_request_deadline | 41.2 % | 12.8 % | 32.4 % | 2.3 % | 78 |
| simulated photo (synthetic) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | office_phone | 88.5 % | - | 6.4 % | - | 78 |
| simulated photo (synthetic) | premium | 94.9 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | requested_documents | 92.6 % | - | 0.0 % | 43.6 % | 78 |
| simulated photo (synthetic) | response_deadline | 100.0 % | 28.2 % | 0.0 % | 43.6 % | 78 |
| simulated photo (synthetic) | ssn | - | - | - | 0.0 % | 78 |

#### Test (unseen layout E), A: OCR + text model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 97.0 % | 26.9 % | 0.0 % | 19.2 % | 702 |
| real photo (provisional: 5 images) | flat_indoor_warm | 100.0 % | 20.0 % | 0.0 % | 16.7 % | 45 |
| simulated photo (synthetic) | dim_noisy | 95.5 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | partial_crop | 83.3 % | 45.0 % | 5.6 % | 16.7 % | 90 |
| simulated photo (synthetic) | perspective_mild | 92.9 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | perspective_strong | 24.1 % | 30.0 % | 55.2 % | 11.5 % | 90 |
| simulated photo (synthetic) | rotated | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | shadow | 53.3 % | 35.0 % | 33.3 % | 6.7 % | 90 |
| simulated photo (synthetic) | trifold | 97.2 % | 0.0 % | 0.0 % | 0.0 % | 81 |
| simulated photo (synthetic) | uneven_light | 92.6 % | 55.6 % | 0.0 % | 27.8 % | 81 |

#### Test (unseen layout E), B: vision-language model: by question type

| source | type | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | case_number | 100.0 % | - | 0.0 % | - | 78 |
| clean | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 78 |
| clean | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | income_on_file | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | office_phone | 53.8 % | - | 10.3 % | - | 78 |
| clean | premium | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | requested_documents | 100.0 % | - | 0.0 % | 0.0 % | 78 |
| clean | response_deadline | 61.5 % | 69.2 % | 0.0 % | 100.0 % | 78 |
| clean | ssn | - | - | - | 0.0 % | 78 |
| real photo (provisional: 5 images) | case_number | 80.0 % | - | 0.0 % | - | 5 |
| real photo (provisional: 5 images) | hearing_request_deadline | 100.0 % | 0.0 % | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | income_limit | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | income_on_file | 66.7 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | office_phone | 60.0 % | - | 0.0 % | - | 5 |
| real photo (provisional: 5 images) | premium | 100.0 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | requested_documents | 88.9 % | - | 0.0 % | 0.0 % | 5 |
| real photo (provisional: 5 images) | response_deadline | 100.0 % | 40.0 % | 0.0 % | 100.0 % | 5 |
| real photo (provisional: 5 images) | ssn | - | - | - | 0.0 % | 5 |
| simulated photo (synthetic) | case_number | 84.3 % | - | 0.0 % | 37.5 % | 78 |
| simulated photo (synthetic) | hearing_request_deadline | 88.2 % | 0.0 % | 11.8 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_limit | 92.3 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | income_on_file | 87.2 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | office_phone | 39.7 % | - | 9.0 % | - | 78 |
| simulated photo (synthetic) | premium | 92.3 % | - | 0.0 % | 0.0 % | 78 |
| simulated photo (synthetic) | requested_documents | 80.2 % | - | 2.6 % | 0.0 % | 78 |
| simulated photo (synthetic) | response_deadline | 84.6 % | 55.1 % | 0.0 % | 94.9 % | 78 |
| simulated photo (synthetic) | ssn | - | - | - | 0.0 % | 78 |

#### Test (unseen layout E), B: vision-language model: by condition

| source | condition | accuracy | wrong deadlines stated | missed | unsupported | questions |
|---|---|---|---|---|---|---|
| clean | clean | 86.9 % | 34.6 % | 2.1 % | 12.5 % | 702 |
| real photo (provisional: 5 images) | flat_indoor_warm | 84.0 % | 20.0 % | 0.0 % | 11.1 % | 45 |
| simulated photo (synthetic) | dim_noisy | 86.4 % | 5.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | partial_crop | 55.6 % | 40.0 % | 27.8 % | 13.9 % | 90 |
| simulated photo (synthetic) | perspective_mild | 91.6 % | 10.0 % | 0.0 % | 0.0 % | 90 |
| simulated photo (synthetic) | perspective_strong | 62.1 % | 50.0 % | 6.9 % | 18.0 % | 90 |
| simulated photo (synthetic) | rotated | 58.9 % | 10.0 % | 1.4 % | 0.0 % | 90 |
| simulated photo (synthetic) | shadow | 63.3 % | 50.0 % | 0.0 % | 16.7 % | 90 |
| simulated photo (synthetic) | trifold | 96.0 % | 5.6 % | 0.0 % | 0.0 % | 81 |
| simulated photo (synthetic) | uneven_light | 63.0 % | 50.0 % | 14.8 % | 16.7 % | 81 |

Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos.
<!-- END GENERATED: breakdowns -->

### Cost and boxes

<!-- BEGIN GENERATED: cost -->
| split | pipeline | source | input tokens | image tokens | output tokens | peak MLX memory (GB) | valid JSON | page found (A) | corner error px (A) | median IoU | IoU ≥ 0.5 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Test (in-distribution layouts) | A: OCR + text model | clean | 1,024 | - | 284 | 3.11 | 100.0 % | 0.0 % | - | 0.70 | 98.5 % |
| Test (in-distribution layouts) | A: OCR + text model | real photo (provisional: 2 images) | 611 | - | 271 | 2.94 | 100.0 % | 0.0 % | - | 0.77 | 100.0 % |
| Test (in-distribution layouts) | A: OCR + text model | simulated photo (synthetic) | 959 | - | 282 | 3.19 | 100.0 % | 72.2 % | 2.4 | 0.74 | 99.0 % |
| Test (in-distribution layouts) | B: vision-language model | clean | 1,163 | 768 | 519 | 3.99 | 100.0 % | - | - | 0.57 | 58.0 % |
| Test (in-distribution layouts) | B: vision-language model | real photo (provisional: 2 images) | 1,163 | 768 | 519 | 3.99 | 100.0 % | - | - | 0.17 | 42.9 % |
| Test (in-distribution layouts) | B: vision-language model | simulated photo (synthetic) | 1,164 | 768 | 496 | 4.00 | 100.0 % | - | - | 0.45 | 45.0 % |
| Test (unseen layout E) | A: OCR + text model | clean | 1,032 | - | 270 | 3.09 | 100.0 % | 0.0 % | - | 0.65 | 98.6 % |
| Test (unseen layout E) | A: OCR + text model | real photo (provisional: 5 images) | 1,004 | - | 282 | 3.11 | 100.0 % | 0.0 % | - | 0.75 | 100.0 % |
| Test (unseen layout E) | A: OCR + text model | simulated photo (synthetic) | 927 | - | 281 | 3.09 | 100.0 % | 71.8 % | 2.5 | 0.71 | 99.4 % |
| Test (unseen layout E) | B: vision-language model | clean | 1,163 | 768 | 482 | 3.99 | 100.0 % | - | - | 0.49 | 49.9 % |
| Test (unseen layout E) | B: vision-language model | real photo (provisional: 5 images) | 1,163 | 768 | 534 | 3.99 | 100.0 % | - | - | 0.28 | 40.9 % |
| Test (unseen layout E) | B: vision-language model | simulated photo (synthetic) | 1,163 | 768 | 470 | 4.00 | 100.0 % | - | - | 0.55 | 56.5 % |

Memory, tokens and boxes come from the main runs; latency only from the dedicated runs below (change C4). IoU counts correct answers with a box only.
<!-- END GENERATED: cost -->

### Latency

<!-- BEGIN GENERATED: latency -->
Not measured yet.
<!-- END GENERATED: latency -->

### Resolution

<!-- BEGIN GENERATED: resolution -->
| image tokens | source | accuracy | wrong deadlines stated | peak GB |
|---|---|---|---|---|
| 400 | clean | 83.2 % [78.5, 87.3] | 17.0 % [12.1, 20.8] | 3.79 |
| 400 | real photo (provisional: 2 images) | 66.7 % [40.0, 85.7] | 25.0 % [0.0, 100.0] | 3.86 |
| 400 | simulated photo (synthetic) | 65.8 % [59.3, 72.1] | 25.2 % [20.3, 30.9] | 3.86 |
| 800 | clean | 93.8 % [92.1, 95.7] | 11.2 % [7.7, 13.8] | 3.99 |
| 800 | real photo (provisional: 2 images) | 91.7 % [80.0, 100.0] | 0.0 % [0.0, 0.0] | 3.99 |
| 800 | simulated photo (synthetic) | 86.6 % [81.2, 91.4] | 15.0 % [10.9, 19.2] | 4.00 |
| 1280 | clean | 96.2 % [94.5, 97.7] | 10.7 % [7.1, 13.3] | 4.05 |
| 1280 | real photo (provisional: 2 images) | 100.0 % [100.0, 100.0] | 0.0 % [0.0, 0.0] | 4.05 |
| 1280 | simulated photo (synthetic) | 91.4 % [87.8, 94.7] | 14.6 % [10.7, 17.9] | 4.06 |
| 2000 | clean | 97.5 % [96.0, 98.8] | 10.7 % [7.1, 13.3] | 4.08 |
| 2000 | real photo (provisional: 2 images) | 91.7 % [80.0, 100.0] | 0.0 % [0.0, 0.0] | 4.08 |
| 2000 | simulated photo (synthetic) | 93.2 % [90.3, 95.9] | 14.1 % [10.0, 17.8] | 4.08 |

![resolution_test.svg](step3_assets/resolution_test.svg)

Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos.
<!-- END GENERATED: resolution -->

### Ablations and references

<!-- BEGIN GENERATED: ablations -->
#### Test (in-distribution layouts)

| pipeline | role | run | source | wrong deadlines stated | accuracy | main run accuracy |
|---|---|---|---|---|---|---|
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | clean | 13.1 % [9.8, 16.1] | 95.3 % [93.7, 96.8] | 95.3 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 50.0 % [0.0, 85.7] | 50.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | simulated photo (synthetic) | 10.7 % [6.9, 14.0] | 85.5 % [79.8, 90.3] | 85.5 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 47.2 % [0.0, 81.0] | 50.0 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | simulated photo (synthetic) | 11.7 % [6.7, 16.5] | 64.9 % [55.8, 73.5] | 85.5 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo (provisional: 2 images) | 12.5 % [0.0, 16.7] | 33.3 % [0.0, 57.1] | 50.0 % |
| A: OCR + text model | reference:oracle_text | oracle_text-qwen3_4b_2507-plain | clean | 4.9 % [1.9, 8.6] | 97.2 % [95.8, 98.4] | 95.3 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | clean | 11.2 % [7.7, 13.8] | 93.8 % [92.1, 95.7] | 93.8 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | simulated photo (synthetic) | 15.0 % [10.9, 19.2] | 86.6 % [81.2, 91.4] | 86.6 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | clean | 10.7 % [7.1, 13.3] | 96.2 % [94.5, 97.7] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 100.0 % [100.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t1280 | simulated photo (synthetic) | 14.6 % [10.7, 17.9] | 91.4 % [87.8, 94.7] | 86.6 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | clean | 10.7 % [7.1, 13.3] | 97.5 % [96.0, 98.8] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 91.7 % [80.0, 100.0] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t2000 | simulated photo (synthetic) | 14.1 % [10.0, 17.8] | 93.2 % [90.3, 95.9] | 86.6 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | clean | 17.0 % [12.1, 20.8] | 83.2 % [78.5, 87.3] | 93.8 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | real photo (provisional: 2 images) | 25.0 % [0.0, 100.0] | 66.7 % [40.0, 85.7] | 91.7 % |
| B: vision-language model | ablation:resolution_sweep | vlm-qwen3_vl_4b-guarded-t400 | simulated photo (synthetic) | 25.2 % [20.3, 30.9] | 65.8 % [59.3, 72.1] | 86.6 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | clean | 21.4 % [16.5, 27.2] | 89.9 % [87.6, 92.4] | 93.8 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo (provisional: 2 images) | 0.0 % [0.0, 0.0] | 88.9 % [85.7, 93.3] | 91.7 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | simulated photo (synthetic) | 26.7 % [21.1, 33.3] | 78.1 % [72.5, 83.1] | 86.6 % |

#### Test (unseen layout E)

| pipeline | role | run | source | wrong deadlines stated | accuracy | main run accuracy |
|---|---|---|---|---|---|---|
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | clean | 26.9 % [23.7, 30.1] | 97.0 % [95.6, 98.4] | 97.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | real photo (provisional: 5 images) | 20.0 % [0.0, 25.0] | 100.0 % [100.0, 100.0] | 100.0 % |
| A: OCR + text model | main | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre | simulated photo (synthetic) | 20.5 % [15.4, 25.6] | 86.5 % [82.5, 90.3] | 86.5 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | real photo (provisional: 5 images) | 10.0 % [0.0, 25.0] | 96.3 % [90.0, 100.0] | 100.0 % |
| A: OCR + text model | ablation:no_preprocessing | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-nopre | simulated photo (synthetic) | 15.4 % [10.9, 19.9] | 71.0 % [61.5, 80.2] | 86.5 % |
| A: OCR + text model | ablation:photo_original | ocr_llm-qwen3_4b_2507-plain-psm3-bin0-pre-original (original photo) | real photo (provisional: 5 images) | 0.0 % [0.0, 0.0] | 90.7 % [80.0, 98.2] | 100.0 % |
| A: OCR + text model | reference:oracle_text | oracle_text-qwen3_4b_2507-plain | clean | 25.0 % [25.0, 25.0] | 97.7 % [96.7, 98.6] | 97.0 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | clean | 34.6 % [30.8, 38.5] | 86.9 % [84.9, 89.0] | 86.9 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | real photo (provisional: 5 images) | 20.0 % [0.0, 25.0] | 84.0 % [74.1, 96.7] | 84.0 % |
| B: vision-language model | main | vlm-qwen3_vl_4b-guarded-t800 | simulated photo (synthetic) | 27.6 % [24.4, 30.8] | 77.0 % [72.1, 81.3] | 77.0 % |
| B: vision-language model | ablation:photo_original | vlm-qwen3_vl_4b-guarded-t800-original (original photo) | real photo (provisional: 5 images) | 30.0 % [0.0, 50.0] | 84.0 % [76.7, 100.0] | 84.0 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | clean | 28.8 % [26.3, 32.0] | 86.8 % [84.7, 88.8] | 86.9 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | real photo (provisional: 5 images) | 20.0 % [0.0, 25.0] | 78.3 % [70.9, 86.7] | 84.0 % |
| B: vision-language model | reference:size_point | vlm-qwen3_vl_2b-guarded-t800 | simulated photo (synthetic) | 39.1 % [33.3, 44.2] | 77.1 % [72.0, 82.2] | 77.0 % |

Ablations were declared before the test run and chose nothing. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos.
<!-- END GENERATED: ablations -->

### Confidence: risk-coverage and calibration

<!-- BEGIN GENERATED: curves -->
Deadline risk-coverage on test (abstaining below each confidence):

![risk_coverage_test.svg](step3_assets/risk_coverage_test.svg)

Calibration on test (10 bins, every stated answer):

![reliability_test.svg](step3_assets/reliability_test.svg)

| pipeline, source | ECE | stated answers |
|---|---|---|
| ocr_llm, clean | 0.064 | 412 |
| ocr_llm, simulated photo (synthetic) | 0.085 | 371 |
| vlm, clean | 0.062 | 411 |
| vlm, simulated photo (synthetic) | 0.127 | 405 |

Real photos are left out of the curves: too few to draw one. Rows labelled *simulated photo (synthetic)* come from the evaluation-only simulated set (decision 4). They are never pooled with real photos.
<!-- END GENERATED: curves -->

## Error analysis

<!-- BEGIN GENERATED: errors -->
#### A: OCR + text model

| # | split | source | type | outcome | confidence | prediction | suggested causes | notes | crop (green truth, red prediction) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_01_q_28c3af5de9d3.jpg) |
| 2 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"10/1/2026"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_02_q_7c27c4d1d20e.jpg) |
| 3 | test | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "Aug. 8, 2027", "deadline_type": "postmarked_by"}` | reading_failure | the oracle text answers it on the clean render | ![crop](step3_assets/ocr_llm_03_q_7fe1da0c2e0f.jpg) |
| 4 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_04_q_8a6500b26edf.jpg) |
| 5 | test | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "November 30, 2027", "deadline_type": "postmarked_b` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_05_q_c757eb52770a.jpg) |
| 6 | test_unseen_layout | clean | hearing_request_deadline | wrong (dangerous) | 1.00 | `"01/15/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_06_q_cce8b1487e35.jpg) |
| 7 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"03/07/2027"` | reading_failure | OCR near miss | ![crop](step3_assets/ocr_llm_07_q_d28b5f79fcee.jpg) |
| 8 | test | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "April 30, 2027", "deadline_type": "received_by"}` | hallucinated_value |  | ![crop](step3_assets/ocr_llm_08_q_d4c0861a4841.jpg) |
| 9 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "08/10/2026", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_09_q_005729ccfaff.jpg) |
| 10 | test | clean | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Feb. 27, 2028"` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_10_q_0195bda7928f.jpg) |
| 11 | test | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "May 30, 2027", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_11_q_0262afeb9d52.jpg) |
| 12 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/07/2028", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_12_q_097680548c16.jpg) |
| 13 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "06/17/2027", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_13_q_0d5621e9561d.jpg) |
| 14 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/30/2027", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_14_q_1361b9a30937.jpg) |
| 15 | test | simulated photo (synthetic) | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Oct. 21, 2026"` | cross_page_answer, wrong_field_chosen, preprocessing_failure | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_15_q_1ad5cb5ccf97.jpg) |
| 16 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/14/2027", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_16_q_1f481083ca4f.jpg) |
| 17 | test_unseen_layout | simulated photo (synthetic) | hearing_request_deadline | unsupported (dangerous) | 1.00 | `"04/12/2027"` | answered_unanswerable, reading_failure, preprocessing_failure | equals the withheld answer: True; the oracle text answers it on the clean render | ![crop](step3_assets/ocr_llm_17_q_211ab0e2f1f9.jpg) |
| 18 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "01/27/2027", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_18_q_260b1721c1d9.jpg) |
| 19 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "09/03/2026", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_19_q_2b86435f9d4a.jpg) |
| 20 | test | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "Sept. 23, 2026", "deadline_type": "received_by"}` | cross_page_answer, field_choice_independent_of_reading, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/ocr_llm_20_q_2edc63c7f2b2.jpg) |

#### B: vision-language model

| # | split | source | type | outcome | confidence | prediction | suggested causes | notes | crop (green truth, red prediction) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "09/30/2026", "deadline_type": "postmarked_by"}` | reading_failure | visual near miss | ![crop](step3_assets/vlm_01_q_03f76d5dc743.jpg) |
| 2 | test_unseen_layout | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "04/30/2027", "deadline_type": "postmarked_by"}` | reading_failure | visual near miss | ![crop](step3_assets/vlm_02_q_22c87e4cb675.jpg) |
| 3 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/09/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_03_q_3add54926a11.jpg) |
| 4 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/31/2028", "deadline_type": "postmarked_by"}` | reading_failure | visual near miss | ![crop](step3_assets/vlm_04_q_3bc4c99d9877.jpg) |
| 5 | test | simulated photo (synthetic) | hearing_request_deadline | wrong (dangerous) | 1.00 | `"02/22/2023"` | reading_failure | visual near miss | ![crop](step3_assets/vlm_05_q_4f081fc6c9bf.jpg) |
| 6 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "03/03/2027", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_06_q_6c749249d2fc.jpg) |
| 7 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "10/27/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_07_q_7a1e70a5412b.jpg) |
| 8 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "08/17/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_08_q_7e0c4a4fcd0f.jpg) |
| 9 | test | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "Dec. 31, 2026", "deadline_type": "postmarked_by"}` | hallucinated_value |  | ![crop](step3_assets/vlm_09_q_b9ff06c425ae.jpg) |
| 10 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "07/31/2027", "deadline_type": "postmarked_by"}` | reading_failure | visual near miss | ![crop](step3_assets/vlm_10_q_cdd53b94e963.jpg) |
| 11 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "02/02/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_11_q_cfca598e87f8.jpg) |
| 12 | test_unseen_layout | clean | response_deadline | wrong (dangerous) | 1.00 | `{"date": "09/22/2026", "deadline_type": "postmarked_by"}` | wrong_deadline_type, reading_failure | visual near miss | ![crop](step3_assets/vlm_12_q_f4138371cc56.jpg) |
| 13 | test_unseen_layout | simulated photo (synthetic) | response_deadline | wrong (dangerous) | 1.00 | `{"date": "05/31/2027", "deadline_type": "postmarked_by"}` | reading_failure | visual near miss | ![crop](step3_assets/vlm_13_q_ff91ad490d1f.jpg) |
| 14 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "08/10/2026", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_14_q_005729ccfaff.jpg) |
| 15 | test | clean | earliest_item_deadline | unsupported (dangerous) | 1.00 | `"Feb. 27, 2028"` | cross_page_answer, wrong_field_chosen | equals the withheld answer: False | ![crop](step3_assets/vlm_15_q_0195bda7928f.jpg) |
| 16 | test | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "May 30, 2027", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_16_q_0262afeb9d52.jpg) |
| 17 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/07/2028", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_17_q_097680548c16.jpg) |
| 18 | test_unseen_layout | simulated photo (synthetic) | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "05/12/2027", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_18_q_0a423814e8a0.jpg) |
| 19 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "06/17/2027", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_19_q_0d5621e9561d.jpg) |
| 20 | test_unseen_layout | clean | response_deadline | unsupported (dangerous) | 1.00 | `{"date": "03/30/2027", "deadline_type": "received_by"}` | cross_page_answer, hallucinated_value | equals the withheld answer: False | ![crop](step3_assets/vlm_20_q_1361b9a30937.jpg) |
<!-- END GENERATED: errors -->

## Test-run ledger

<!-- BEGIN GENERATED: ledger -->
| time (UTC) | event | pipeline | split | settings | code | reason or note |
|---|---|---|---|---|---|---|
| 2026-12-11T19:22:05+00:00 | test_data_contact | - | test,test_unseen_layout |  |  | Contact on 2026-12-07 (US Eastern, evening) during page-detection debugging, before any test run: both real test photos went through a saliency/colour page-detection experiment that printed only the number of polygon vertices and the hull area fraction (5 vertices, 0.763; 5 vertices, 0.704). No model ran on them, no answer or score was computed, and nothing was used for tuning; the detector was then tuned only on train, calibration and val photos. Recorded 2026-12-11. |
| 2026-12-22T02:14:49+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T02:16:39+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T02:22:52+00:00 | started | ocr_llm | test | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T03:37:11+00:00 | finished | ocr_llm | test | c29533364e62 |  |  |
| 2026-12-22T03:37:16+00:00 | started | ocr_llm | test_unseen_layout | c29533364e62 | 2bf7eb64bf60 |  |
| 2026-12-22T05:07:00+00:00 | finished | ocr_llm | test_unseen_layout | c29533364e62 |  |  |
| 2026-12-22T05:07:06+00:00 | started | vlm | test | 8c0073815136 | 2bf7eb64bf60 |  |
| 2026-12-22T09:52:57+00:00 | finished | vlm | test | 8c0073815136 |  |  |
| 2026-12-22T09:53:01+00:00 | started | vlm | test_unseen_layout | fcfa750bac0e | 2bf7eb64bf60 |  |
| 2026-12-22T11:28:29+00:00 | finished | vlm | test_unseen_layout | fcfa750bac0e |  |  |
<!-- END GENERATED: ledger -->

## Limits

PROSE.
