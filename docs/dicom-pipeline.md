# DICOM · NIfTI 파이프라인과 전처리

[README](../README.md) · [아키텍처](architecture.md) · [부피](volume-measurement.md) · [한계](limitations.md)

## 1. 전체 흐름

```mermaid
flowchart TD
    A["폴더"] --> B["iter_candidate_files<br/>확장자 · 크기 · DICM 프리앰블 검사"]
    B --> C["discover_dicom_series<br/>픽셀 없이 태그만 읽고 SeriesInstanceUID로 묶기"]
    C --> D["series_sort_key<br/>MR 본 촬영 우선, scout 후순위"]
    D --> E["load_dicom_volume<br/>slice_sort_key로 정렬"]
    E --> F["get_pixels<br/>RescaleSlope · Intercept 적용"]
    F --> G["stack_arrays<br/>z,y,x 볼륨"]
    N["NIfTI 파일"] --> O["load_nifti<br/>RAS 표준화 후 x,y,z → z,y,x"]
    G --> M["MRIData"]
    O --> M
    M --> P["normalize_intensity"]
    P --> Q["slice_from_plane → PNG"]
```

## 2. 코드 위치

| 단계 | 파일 | 함수 |
|---|---|---|
| 시리즈 탐색 | [utils/dicom_loader.py](../utils/dicom_loader.py) | `discover_dicom_series`, `iter_candidate_files`, `has_dicom_preamble` |
| 시리즈 우선순위 | 같은 파일 | `series_sort_key` |
| 볼륨 구성 | 같은 파일 | `load_dicom_volume`, `slice_sort_key`, `get_pixels`, `stack_arrays` |
| 촬영 방향 판별 | 같은 파일 | `infer_plane` |
| 공통 자료형 | [mri_loader.py](../mri_loader.py) | `MRIData`, `load_dicom`, `load_nifti`, `load_nifti_mask` |
| 저장 | 같은 파일 | `save_nifti_volume`, `save_nifti_mask` |
| 전처리 | [preprocessing.py](../preprocessing.py) | `normalize_intensity`, `slice_from_plane`, `plane_length` |

## 3. DICOM 처리

**탐색.** `stop_before_pixels=True`와 `specific_tags`로 필요한 태그만 읽습니다. 환자 이름과 환자 번호는 탐색 태그 목록에 없습니다. 다만 `StudyDate`와 `SeriesDescription`은 읽어서 API와 PDF에 표시하므로 비식별 처리로 볼 수는 없습니다.

**강도 변환.** 저장된 픽셀값 $p$를 다음과 같이 변환합니다.

$$I = p \cdot \text{RescaleSlope} + \text{RescaleIntercept}$$

**간격.** `(slice, row, column)` 순서의 mm 값입니다. 슬라이스 간격은 `SpacingBetweenSlices`, `SliceThickness`, 1.0 순으로 선택합니다.

**방향 판별.** `ImageOrientationPatient`의 행·열 방향 벡터로 법선을 구합니다.

$$\mathbf{n} = \mathbf{r} \times \mathbf{c}$$

$|\mathbf{n}|$의 최대 성분이 0.75 이상이면 x→sagittal, y→coronal, z→axial로 판정하고, 아니면 시리즈 설명 문자열로 추정합니다.

## 4. NIfTI 처리

`load_nifti`는 `nib.as_closest_canonical`로 RAS에 가장 가까운 축으로 바꾼 뒤 `(x, y, z)`를 `(z, y, x)`로 전치합니다. 4D 파일은 첫 번째 볼륨만 사용합니다. 저장 함수는 반대로 전치하므로, 같은 affine을 쓰는 저장·재로딩은 값과 간격이 유지됩니다(`test_existing_nifti_roundtrip_and_axial_slices`).

## 5. 강도 정규화

볼륨마다 1 백분위수 $P_1$과 99.5 백분위수 $P_{99.5}$로 자르고 0~1로 맞춥니다.

$$\hat{I} = \frac{\mathrm{clip}(I, P_1, P_{99.5}) - P_1}{P_{99.5} - P_1}$$

두 값이 같으면 최솟값·최댓값을 사용하고, 그래도 같으면 0으로 채웁니다. MRI 강도는 장비마다 척도가 다르므로 볼륨 단위의 상대 정규화를 사용합니다. N4 편향장 보정, 리샘플링, 정합은 **구현되어 있지 않습니다.**

## 6. 검증 결과와 확인된 결함

합성 DICOM(12장, 32×40, PixelSpacing 0.5/0.8)과 NIfTI로 확인했습니다. 환자 데이터는 사용하지 않았습니다.

| 항목 | 결과 |
|---|---|
| 볼륨 형태와 간격 | 정상: `(12, 32, 40)`, `(2.5, 0.5, 0.8)` |
| Rescale 적용 | 정상 |
| sagittal 방향 판별 | 정상 |
| **촬영 방향과 화면 단면 이름** | **결함.** `slice_from_plane`은 0번 축을 항상 axial로 간주합니다. sagittal로 촬영한 DICOM에서 "sagittal"을 고르면 원본 sagittal 영상(32×40)이 아니라 재구성된 다른 단면(12×32)이 나옵니다 |
| **슬라이스 순서** | **위험.** `InstanceNumber`를 우선하고 위치는 z 성분만 보조로 씁니다. 번호가 역순이면 볼륨도 뒤집힙니다. 법선 방향 투영 $\mathbf{IPP}\cdot\mathbf{n}$을 쓰지 않습니다 |
| **불균일 간격** | **위험.** 간격이 2 mm와 4 mm로 섞인 시리즈도 경고 없이 읽습니다 |
| **DICOM affine** | **위험.** 간격만 담은 대각 행렬입니다. 원점과 방향이 없어 내보낸 NIfTI를 환자 좌표로 해석할 수 없습니다 |
| **NIfTI 마스크 축** | **결함.** `load_nifti`는 RAS로 표준화하지만 `load_nifti_mask`는 하지 않습니다. RAS가 아닌 외부 마스크는 영상과 좌우가 어긋날 수 있습니다(실제로 x축 반전 재현) |

앱이 스스로 저장한 마스크는 이미 표준화된 affine을 쓰므로 마지막 결함의 영향을 받지 않습니다. 외부에서 가져온 `target_mask.nii.gz`나 `brain_mask.nii.gz`가 위험합니다.

`tests/`에는 DICOM 로더 테스트가 없습니다. 위 항목은 이번 문서 작업에서 임시 스크립트로 확인한 것입니다. 개선 순서는 [한계와 로드맵](limitations.md)에 있습니다.
