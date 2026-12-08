import hashlib
import json
from pathlib import Path
import numpy as np
from mri_loader import load_nifti, load_nifti_mask, save_nifti_mask, save_nifti_volume
from preprocessing import normalize_intensity, slice_from_plane

SOURCE = 'Self-generated CC0 synthetic ellipsoid ROI volumes; no patient scans or anatomical labels'
CONDITIONS = ['standard', 'low_contrast', 'high_noise']


def split_ids(records, seed):
    rng = np.random.default_rng(seed)
    result = dict(train=[], validation=[], test=[])
    for condition in CONDITIONS:
        ids = sorted(r['volume_id'] for r in records if r['condition'] == condition)
        if len(ids) < 5 or len(ids) % 5:
            raise ValueError('Need a multiple of five volumes per condition')
        ids = rng.permutation(ids).tolist()
        n = len(ids)//5
        result['train'] += ids[:3*n]
        result['validation'] += ids[3*n:4*n]
        result['test'] += ids[4*n:]
    validate_split(result, [r['volume_id'] for r in records])
    return result


def validate_split(split, ids):
    groups = [set(split[k]) for k in ['train','validation','test']]
    if any(len(split[k]) != len(set(split[k])) for k in split):
        raise ValueError('Duplicate volume ID within split')
    if any(groups[i] & groups[j] for i,j in [(0,1),(0,2),(1,2)]):
        raise ValueError('Volume ID leakage across splits')
    if len(ids) != len(set(ids)) or set.union(*groups) != set(ids):
        raise ValueError('Incomplete or duplicate source volume IDs')


def generate(folder, seed=42):
    folder = Path(folder)
    if (folder/'manifest.json').exists():
        raise FileExistsError('Dataset already exists; reuse it or choose a new directory')
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    z,y,x = np.mgrid[:8,:64,:64]
    head = ((x-31.5)/27)**2+((y-31.5)/26)**2 < 1
    affine = np.diag([1.,1.,1.5,1.])
    records = []
    for condition in CONDITIONS:
        for number in range(20):
            volume_id = f'{condition}-{number:02d}'
            cx,cy = rng.uniform(23,40,2)
            rx,ry = rng.uniform(7,12,2)
            roi = ((x-cx)/rx)**2+((y-cy)/ry)**2+((z-3.5)/2.4)**2 < 1
            if number % 10 == 0:
                roi[:] = False  # Entirely empty volumes in addition to empty edge slices.
            noise = {'standard':.025,'low_contrast':.035,'high_noise':.14}[condition]
            contrast = {'standard':.45,'low_contrast':.07,'high_noise':.30}[condition]
            volume = .03 + head*(.23+.025*np.sin(x/7)+.02*np.cos(y/9))
            volume = volume + contrast*roi + rng.normal(0,noise,roi.shape)
            # Bright non-target distractor outside the central ROI search region.
            distractor = (x-13)**2+(y-14)**2 < 3**2
            volume += .25*distractor
            volume = np.maximum(volume,0).astype(np.float32)
            image_name,mask_name = volume_id+'.nii.gz',volume_id+'_roi.nii.gz'
            save_nifti_volume(volume,affine,folder/image_name)
            save_nifti_mask(roi,affine,folder/mask_name)
            records.append({'volume_id':volume_id,'condition':condition,'image':image_name,'mask':mask_name,
                            'image_sha256':hashlib.sha256((folder/image_name).read_bytes()).hexdigest(),
                            'mask_sha256':hashlib.sha256((folder/mask_name).read_bytes()).hexdigest()})
    manifest = {'source':SOURCE,'seed':seed,'shape_zyx':[8,64,64],'spacing_zyx_mm':[1.5,1,1],
                'records':records,'splits':split_ids(records,seed)}
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2))
    return manifest


def read_manifest(folder):
    manifest = json.loads((Path(folder)/'manifest.json').read_text())
    validate_split(manifest['splits'],[r['volume_id'] for r in manifest['records']])
    return manifest


def load_group(folder, manifest, role):
    wanted = set(manifest['splits'][role])
    volumes = []
    for record in manifest['records']:
        if record['volume_id'] not in wanted:
            continue
        for field in ['image','mask']:
            path = Path(folder)/record[field]
            if hashlib.sha256(path.read_bytes()).hexdigest() != record[field+'_sha256']:
                raise ValueError('Dataset checksum mismatch')
        image = load_nifti(Path(folder)/record['image'])
        mask = load_nifti_mask(Path(folder)/record['mask'])
        if mask.shape != image.volume.shape or list(mask.shape) != manifest['shape_zyx']:
            raise ValueError('Image/mask shape mismatch')
        normalized = normalize_intensity(image.volume)
        images = np.stack([slice_from_plane(normalized,'axial',i) for i in range(mask.shape[0])])
        volumes.append(dict(record,images=images,masks=mask))
    return volumes


def flatten(volumes):
    return (np.concatenate([v['images'] for v in volumes]).astype(np.float32),
            np.concatenate([v['masks'] for v in volumes]).astype(np.float32))
