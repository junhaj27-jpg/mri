import hashlib
import io
import json
from pathlib import Path
import shutil
import uuid
import numpy as np
import pytest
import torch
from PIL import Image
from mri_loader import save_nifti_mask,save_nifti_volume,load_nifti,load_nifti_mask
from preprocessing import normalize_intensity,slice_from_plane
from utils.overlays import mask_rgba,draw_slice_png
from utils.tumor_analysis import find_bright_candidate_mask
from segmentation.data import split_ids,validate_split,CONDITIONS,load_group
from segmentation.metrics import overlap,baseline,summarize
from segmentation.model import TinyUNet,VERSION
from segmentation.evaluate import load_checkpoint

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def workspace():
    folder=ROOT/'.test-work'/str(uuid.uuid4())
    folder.mkdir(parents=True)
    try:
        yield folder
    finally:
        shutil.rmtree(folder)


def test_volume_split_is_complete_reproducible_and_disjoint():
    records=[{'volume_id':f'{c}-{i}','condition':c} for c in CONDITIONS for i in range(20)]
    split=split_ids(records,42)
    assert split==split_ids(records,42)
    assert [len(split[k]) for k in ['train','validation','test']]==[36,12,12]
    # Explicit slice identities derived after assigning whole volume IDs.
    groups=[{(v,z) for v in split[role] for z in range(8)} for role in ['train','validation','test']]
    assert not groups[0]&groups[1] and not groups[0]&groups[2] and not groups[1]&groups[2]
    split['test'][0]=split['train'][0]
    with pytest.raises(ValueError,match='leakage'):
        validate_split(split,[r['volume_id'] for r in records])


def test_existing_nifti_roundtrip_and_axial_slices(workspace):
    volume=np.arange(8*16*16,dtype=np.float32).reshape(8,16,16)
    mask=volume>1000
    affine=np.diag([1.,1.,1.5,1.])
    save_nifti_volume(volume,affine,workspace/'image.nii.gz')
    save_nifti_mask(mask,affine,workspace/'mask.nii.gz')
    loaded=load_nifti(workspace/'image.nii.gz')
    np.testing.assert_array_equal(loaded.volume,volume)
    np.testing.assert_array_equal(load_nifti_mask(workspace/'mask.nii.gz'),mask)
    assert loaded.spacing==(1.5,1.,1.)
    np.testing.assert_array_equal(slice_from_plane(loaded.volume,'axial',2),volume[2])
    normalized=normalize_intensity(loaded.volume)
    assert np.isfinite(normalized).all() and normalized.min()==0 and normalized.max()==1


@pytest.mark.parametrize('pred,truth,expected',[
    ([0,0],[0,0],(1,1)),([1,0],[0,0],(0,0)),([0,0],[1,0],(0,0)),
    ([1,1,0],[0,1,1],(.5,1/3)),([1,0],[1,0],(1,1))])
def test_overlap_empty_and_nonempty(pred,truth,expected):
    result=overlap(pred,truth)
    assert (result['dice'],result['iou'])==pytest.approx(expected)


def test_aggregation_exposes_empty_case_inflation():
    volumes=[dict(volume_id='empty',condition='standard',masks=np.zeros((2,4,4),bool)),
             dict(volume_id='positive',condition='standard',masks=np.ones((2,4,4),bool))]
    result=summarize(volumes,[np.zeros((2,4,4),bool),np.zeros((2,4,4),bool)])
    assert result['macro_volume']['dice']==.5
    assert result['macro_volume_positive_truth']['dice']==0
    assert result['macro_slice_positive_truth']['dice']==0
    assert result['pooled_voxel']['dice']==0
    assert result['empty_truth_slices']==2 and result['empty_truth_volumes']==1


def test_baseline_reuses_existing_bright_candidate_code():
    image=np.zeros((32,32),np.float32)
    image[8:20,8:20]=1
    np.testing.assert_array_equal(baseline(image[None],95)[0],find_bright_candidate_mask(image,95,8))
    assert not baseline(np.zeros((1,32,32),np.float32),95).any()


def test_shared_overlay_preserves_viewer_color_and_png():
    mask=np.zeros((8,8),bool)
    mask[2:5,2:5]=True
    rgba=mask_rgba(mask)
    np.testing.assert_allclose(rgba[3,3],[1,.88,0,.35])
    np.testing.assert_array_equal(rgba[0,0],np.zeros(4))
    image=Image.open(io.BytesIO(draw_slice_png(np.zeros((8,8)),mask)))
    assert image.format=='PNG' and image.size[0]>0


def test_unet_checkpoint_roundtrip_and_corruption(workspace):
    torch.set_num_threads(1)
    torch.manual_seed(42)
    model=TinyUNet().eval()
    x=torch.rand(2,1,32,32)
    with torch.no_grad():
        expected=model(x)
    assert expected.shape==x.shape
    torch.save(model.state_dict(),workspace/'best.pt')
    selection={'version':VERSION,'unet':{'base_channels':8,'checkpoint_sha256':hashlib.sha256((workspace/'best.pt').read_bytes()).hexdigest()}}
    (workspace/'selection.json').write_text(json.dumps(selection))
    loaded,_=load_checkpoint(workspace)
    with torch.no_grad():
        torch.testing.assert_close(loaded(x),expected)
    (workspace/'best.pt').write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='checksum'):
        load_checkpoint(workspace)


def test_training_never_loads_test_and_selects_on_validation(workspace,monkeypatch):
    import segmentation.train as training
    data=workspace/'data'
    data.mkdir()
    manifest={'source':'Synthetic unit-test fixture','seed':42,'shape_zyx':[2,16,16],
              'splits':{'train':['a'],'validation':['b'],'test':['heldout']},
              'records':[{'volume_id':v,'condition':'standard'} for v in ['a','b','heldout']]}
    (data/'manifest.json').write_text(json.dumps(manifest))
    calls=[]
    def loader(folder,manifest,role):
        assert role in ['train','validation'], 'Training tried to load held-out test'
        calls.append(role)
        images=np.zeros((2,16,16),np.float32)
        masks=np.zeros_like(images,dtype=bool)
        images[:,5:11,5:11]=1
        masks[:,5:11,5:11]=True
        return [dict(volume_id=manifest['splits'][role][0],condition='standard',images=images,masks=masks)]
    monkeypatch.setattr(training,'load_group',loader)
    selected=training.run(data,workspace/'run',epochs=1,seed=42)
    assert calls==['train','validation']
    assert selected['baseline']['validation_macro_volume_dice']==max(c['validation_macro_volume_dice'] for c in selected['baseline']['candidates'])
    assert selected['unet']['checkpoint_epoch']==1
    assert selected['unet']['probability_threshold'] in [.35,.5,.65]


def test_loader_rejects_modified_volume(workspace):
    image,mask=workspace/'image.nii.gz',workspace/'mask.nii.gz'
    image.write_bytes(b'expected image')
    mask.write_bytes(b'expected mask')
    record={'volume_id':'a','image':image.name,'mask':mask.name,
            'image_sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
            'mask_sha256':hashlib.sha256(mask.read_bytes()).hexdigest()}
    manifest={'splits':{'train':['a']},'records':[record]}
    image.write_bytes(b'changed')
    with pytest.raises(ValueError,match='checksum'):
        load_group(workspace,manifest,'train')
