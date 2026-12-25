# Marching Cubes와 3D 시각화

[README](../README.md) · [분할](segmentation.md) · [부피](volume-measurement.md) · [한계](limitations.md)

## 1. 처리 흐름

```mermaid
flowchart TD
    A["이진 마스크"] --> B["prepare_mesh_mask<br/>축소 · 구멍 채우기 · 작은 조각 제거 · closing"]
    B --> C["skimage marching_cubes<br/>level 0.5, 복셀 간격 반영"]
    C --> D{"면 240,000개 초과?"}
    D -- 예 --> E["축소율 · step 증가 후 재시도<br/>최대 5회"]
    E --> B
    D -- 아니오 --> F["퇴화 면 제거 → 최대 연결 요소"]
    F --> G["trimesh 후처리 · 평활화"]
    G --> H["validate_mesh_quality"]
    H --> I["GLB / STL"]
    I --> J["Plotly 또는 Three.js"]
```

## 2. 알고리즘

Marching Cubes는 격자의 인접한 8개 점으로 이루어진 정육면체마다 등위면이 지나는 모서리를 찾아 삼각형을 만듭니다. 이진 마스크에서는 등위값 $c = 0.5$를 사용합니다. 값 $v_1, v_2$를 가진 두 격자점 사이의 교점은 선형 보간으로 구합니다.

$$\mathbf{p} = \mathbf{p}_1 + \frac{c - v_1}{v_2 - v_1}(\mathbf{p}_2 - \mathbf{p}_1)$$

`spacing`을 전달하므로 정점 좌표의 단위는 mm입니다.

**평활화.** `smooth_vertices`는 이웃 정점 평균 쪽으로 이동합니다.

$$\mathbf{v}_i' = 0.65\,\mathbf{v}_i + 0.35\,\frac{1}{|\mathcal{N}(i)|}\sum_{j \in \mathcal{N}(i)} \mathbf{v}_j$$

## 3. 코드 위치

모두 [mesh_builder.py](../mesh_builder.py)에 있습니다.

| 함수 | 역할 |
|---|---|
| `build_brain_mesh_from_mask` | 메모리의 마스크로 메시 생성, 크기 초과 시 재시도 |
| `build_final_brain_mesh_from_mask` | 신뢰 가능한 출처의 마스크만 허용 |
| `build_mesh_from_mask` | 마스크 파일에서 바로 GLB 생성 |
| `keep_largest_mesh_component`, `remove_degenerate_faces` | 메시 정리 |
| `validate_mesh_quality` | 연결 요소, 열린 모서리, 범위 경고 |
| `export_glb`, `export_stl` | 내보내기 |

영역별 메시는 [region_segmentation.py](../region_segmentation.py)의 `build_region_mesh`가 만듭니다.

## 4. 표시

| 화면 | 방식 |
|---|---|
| 디버그 미리보기 | `/api/threejs_viewer`: Three.js 0.164.1, OrbitControls, GLTFLoader |
| 최종·영역 메시 | `/api/mesh_plot`, `/api/regions/mesh_plot`: Plotly |
| Streamlit | Plotly, STL 다운로드 |

Three.js는 jsDelivr CDN에서 불러옵니다. 인터넷이 없으면 GLB를 직접 해석하는 canvas 대체 화면을 사용합니다. 폐쇄망에 배포하려면 파일을 내장해야 합니다.

## 5. 수치 확인

반지름 25 복셀 구(간격 1 mm)로 새로 실행한 결과입니다. 해석적 부피는 65,449.8 mm³, 복셀 부피는 65,752 mm³입니다.

| 설정 | 메시 부피 (mm³) | 해석값 대비 | 면 수 | 닫힌 메시 |
|---|---:|---:|---:|---|
| 축소 1, 평활화 없음 | 65,701.3 | +0.38% | 23,708 | 예 |
| 기본값 (축소 2, step 2) | 64,131.9 | −2.01% | 1,520 | 예 |
| 미리보기 (축소 4, 평활화 3) | 62,731.4 | −4.15% | 1,520 | 예 |

축소와 평활화를 할수록 메시가 작아집니다. **부피는 메시가 아니라 복셀에서 계산해야 합니다.** 현재 구현도 그렇게 되어 있습니다.

## 6. 확인된 결함

### 6.1 비등방 간격에서 최종 메시가 왜곡됨 (우선순위 높음)

`build_mesh_from_mask`는 파일을 `(x, y, z)` 순서로 읽는데, [backend/server.py](../backend/server.py)의 `api_build_mesh`와 `api_build_debug_mesh`는 `(z, y, x)` 순서의 간격을 넘깁니다. 간격이 z/y/x = 3/1/1 mm인 상자로 재현했습니다.

| 호출 방식 | 메시 크기 x/y/z (mm) |
|---|---|
| 실제 크기 | 18 / 12 / 18 |
| 간격 생략 (파일 헤더 사용) | 18 / 12 / 18 |
| **서버와 같은 호출** | **54 / 12 / 6** |

등방성 영상에서는 드러나지 않고, 두꺼운 슬라이스 영상에서 크게 틀어집니다. `spacing` 인자를 넘기지 않으면 해결됩니다. 이번 작업 범위는 문서이므로 코드는 수정하지 않았습니다.

### 6.2 `gaussian_sigma`가 적용되지 않음

`prepare_mesh_mask`는 `gaussian_sigma`를 받지만 본문에서 사용하지 않습니다. 값 0과 5의 메시가 완전히 같았습니다. 화면의 "Gaussian sigma" 조절은 이 경로에서 효과가 없는데도 메타데이터에는 적용된 것처럼 기록됩니다.

### 6.3 축 순서로 인한 좌우 반전 가능성

메모리 경로의 메시는 `(z, y, x)`를 그대로 3D 좌표로 사용합니다. x와 z를 맞바꾸는 변환은 행렬식이 −1이므로 거울상이 됩니다. 파일 경로는 `(x, y, z)`여서 두 경로의 메시 방향도 서로 다릅니다. **3D 화면으로 좌우를 판단하면 안 됩니다.**

### 6.4 평활화 중복

`build_brain_mesh_from_mask`는 trimesh Laplacian과 `smooth_vertices`를 차례로 적용합니다. 표의 추가 부피 감소와 관련이 있을 수 있습니다.
