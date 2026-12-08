import argparse
import csv
import hashlib
import json
from pathlib import Path
import time
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import torch
from utils.overlays import mask_rgba,draw_slice_png
from .data import read_manifest,load_group,CONDITIONS
from .metrics import baseline,summarize,overlap
from .model import TinyUNet,VERSION
from .train import probabilities


def load_checkpoint(folder):
    folder=Path(folder)
    selection=json.loads((folder/'selection.json').read_text())
    if selection['version']!=VERSION:
        raise ValueError('Unsupported model version')
    if hashlib.sha256((folder/'best.pt').read_bytes()).hexdigest()!=selection['unet']['checkpoint_sha256']:
        raise ValueError('Checkpoint checksum mismatch')
    model=TinyUNet(selection['unet']['base_channels'])
    model.load_state_dict(torch.load(folder/'best.pt',map_location='cpu',weights_only=True))
    model.eval()
    return model,selection


def gallery(out,volumes,threshold_masks,unet_masks):
    # Predeclared illustrative selection: first sorted ID per condition,
    # largest GT cross-section, plus the first empty slice. No score ranking.
    chosen=[]
    for condition in CONDITIONS:
        idx=min((i for i,v in enumerate(volumes) if v['condition']==condition and v['masks'].any()),key=lambda i:volumes[i]['volume_id'])
        chosen.append((idx,int(volumes[idx]['masks'].sum((1,2)).argmax())))
    empty=next((i,z) for i,v in enumerate(volumes) for z in range(len(v['masks'])) if not v['masks'][z].any())
    chosen.append(empty)
    fig,axes=plt.subplots(4,5,figsize=(15,12),dpi=130)
    examples=[]
    for row,(idx,z) in enumerate(chosen):
        v=volumes[idx]
        image,truth=v['images'][z],v['masks'][z]
        bm,um=threshold_masks[idx][z],unet_masks[idx][z]
        arrays=[image,truth,bm,um,image]
        labels=['Input (normalized)','Ground truth ROI','Threshold','Tiny U-Net','U-Net overlay']
        for col in range(5):
            ax=axes[row,col]
            ax.imshow(arrays[col],cmap='gray',vmin=0,vmax=1)
            if col==4:
                ax.imshow(mask_rgba(um))
            ax.set_title(labels[col],fontsize=10)
            ax.set_xticks([])
            ax.set_yticks([])
        axes[row,0].set_ylabel(f"{v['volume_id']}\nz={z}",fontsize=9)
        axes[row,2].set_xlabel(f"Dice {overlap(bm,truth)['dice']:.3f}")
        axes[row,3].set_xlabel(f"Dice {overlap(um,truth)['dice']:.3f}")
        name=f'example_{row+1}_overlay.png'
        (out/name).write_bytes(draw_slice_png(image,um))
        examples.append({'volume_id':v['volume_id'],'condition':v['condition'],'slice_index':z,
                         'empty_truth':not bool(truth.any()),'threshold':overlap(bm,truth),'unet':overlap(um,truth),'overlay_file':name})
    fig.suptitle('Synthetic ROI segmentation only — no patient data / no diagnostic claim',fontsize=13)
    fig.tight_layout(rect=(0,0,1,.97))
    fig.savefig(out/'comparison.png')
    plt.close(fig)
    return examples


def run(data,folder):
    torch.set_num_threads(1)
    folder=Path(folder)
    model,selection=load_checkpoint(folder)
    if hashlib.sha256((Path(data)/'manifest.json').read_bytes()).hexdigest()!=selection['manifest_sha256']:
        raise ValueError('Dataset manifest differs from frozen training selection')
    manifest=read_manifest(data)
    test=load_group(data,manifest,'test')
    start=time.perf_counter()
    bm=[baseline(v['images'],selection['baseline']['percentile']) for v in test]
    baseline_seconds=time.perf_counter()-start
    start=time.perf_counter()
    um=[p>=selection['unet']['probability_threshold'] for p in probabilities(model,test)]
    unet_seconds=time.perf_counter()-start
    metrics={'source':manifest['source'],'seed':selection['seed'],'split_unit':'original volume ID; all 8 slices stay together',
             'selection':'Frozen validation-selected baseline percentile, checkpoint and probability threshold; no test tuning',
             'aggregation':'Primary: macro mean of per-volume 3D voxel overlap after 2D slice inference. Secondary: macro slice / positive-GT slice and pooled voxels. Both empty=1; only one empty=0.',
             'environment':selection['environment'],'test':{'Threshold':summarize(test,bm),'Tiny U-Net':summarize(test,um)},
             'test_inference_seconds':{'Threshold':baseline_seconds,'Tiny U-Net':unet_seconds},
             'examples':gallery(folder,test,bm,um)}
    (folder/'metrics.json').write_text(json.dumps(metrics,indent=2,allow_nan=False))
    with (folder/'per_volume.csv').open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=['model','volume_id','condition','dice','iou'])
        writer.writeheader()
        for model_name,result in metrics['test'].items():
            for row in result['per_volume']:
                writer.writerow(dict(model=model_name,**row))
    print(json.dumps({name:value['macro_volume'] for name,value in metrics['test'].items()},indent=2))
    return metrics


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--data',default='data/synthetic_segmentation')
    p.add_argument('--run',default='artifacts/synthetic_segmentation')
    a=p.parse_args()
    run(a.data,a.run)
