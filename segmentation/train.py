import argparse
import csv
import hashlib
import json
import platform
import time
from pathlib import Path
import numpy as np
import torch
from .data import read_manifest,load_group,flatten
from .metrics import baseline,summarize
from .model import TinyUNet,VERSION


def probabilities(model,volumes):
    model.eval()
    result=[]
    with torch.inference_mode():
        for volume in volumes:
            x=torch.from_numpy(volume['images'].astype(np.float32))[:,None]
            result.append(torch.sigmoid(model(x)).numpy()[:,0])
    return result


def run(data,out,epochs=40,seed=42):
    if epochs < 1:
        raise ValueError('epochs must be positive')
    torch.set_num_threads(1)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)
    rng=np.random.default_rng(seed)
    data,out=Path(data),Path(out)
    if (out/'selection.json').exists():
        raise FileExistsError('Run already exists; choose a new output directory')
    out.mkdir(parents=True,exist_ok=True)
    manifest=read_manifest(data)
    # No test images or masks are loaded by this entry point.
    train=load_group(data,manifest,'train')
    validation=load_group(data,manifest,'validation')
    selection={'version':VERSION,'seed':seed,'dataset_seed':manifest['seed'],'source':manifest['source'],
               'manifest_sha256':hashlib.sha256((data/'manifest.json').read_bytes()).hexdigest(),
               'selection_role':'validation only; macro mean of per-volume Dice; test not loaded during training',
               'normalization':'existing normalize_intensity, per-volume 1st/99.5th percentiles; no labels, no cross-volume fitting',
               'splits':manifest['splits'],'volumes':{k:len(v) for k,v in manifest['splits'].items()},
               'slices':{k:len(v)*manifest['shape_zyx'][0] for k,v in manifest['splits'].items()},
               'environment':{'platform':platform.platform(),'processor':platform.processor(),'python':platform.python_version(),
                              'torch':torch.__version__,'numpy':np.__version__,'device':'cpu','torch_threads':1}}
    start=time.perf_counter()
    candidates=[]
    for percentile in [70,80,85,90,92,95,97,99]:
        score=summarize(validation,[baseline(v['images'],percentile) for v in validation])['macro_volume']['dice']
        candidates.append({'percentile':percentile,'validation_macro_volume_dice':score})
    selected=max(candidates,key=lambda c:c['validation_macro_volume_dice'])
    selection['baseline']=dict(selected,candidates=candidates,min_area_px=8,
                               selection_seconds=time.perf_counter()-start)
    x,y=flatten(train)
    tx,ty=torch.from_numpy(x)[:,None],torch.from_numpy(y)[:,None]
    positive_weight=float(np.clip((y.size-y.sum())/max(y.sum(),1),1,15))
    criterion=torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor(positive_weight))
    model=TinyUNet()
    optimizer=torch.optim.Adam(model.parameters(),lr=.001)
    start=time.perf_counter()
    best_score=-1
    history=[]
    for epoch in range(1,epochs+1):
        model.train()
        indices=rng.permutation(len(tx))
        losses=[]
        for offset in range(0,len(tx),16):
            idx=indices[offset:offset+16]
            optimizer.zero_grad()
            logits=model(tx[idx])
            prob=torch.sigmoid(logits)
            truth=ty[idx]
            dice=(2*(prob*truth).sum((1,2,3))+1)/(prob.sum((1,2,3))+truth.sum((1,2,3))+1)
            loss=criterion(logits,truth)+1-dice.mean()
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach()))
        probs=probabilities(model,validation)
        scores=[(summarize(validation,[p>=threshold for p in probs])['macro_volume']['dice'],threshold) for threshold in [.35,.5,.65]]
        score,threshold=max(scores,key=lambda p:p[0])
        history.append({'epoch':epoch,'train_loss':float(np.mean(losses)),'validation_macro_volume_dice':score,'probability_threshold':threshold})
        if score>best_score:
            best_score=score
            torch.save(model.state_dict(),out/'best.pt')
            selection['unet']={'checkpoint_epoch':epoch,'probability_threshold':threshold,
                               'validation_macro_volume_dice':score}
        print(f'epoch={epoch} train_loss={np.mean(losses):.4f} validation_dice={score:.4f}',flush=True)
    selection['unet'].update(training_seconds=time.perf_counter()-start,epochs=epochs,base_channels=8,
                             parameters=sum(p.numel() for p in model.parameters()),positive_weight=positive_weight,
                             batch_size=16,learning_rate=.001,loss='BCEWithLogitsLoss(train-only positive weight) + soft Dice',
                             probability_candidates=[.35,.5,.65],checkpoint_sha256=hashlib.sha256((out/'best.pt').read_bytes()).hexdigest())
    (out/'selection.json').write_text(json.dumps(selection,indent=2,allow_nan=False))
    (out/'manifest.json').write_bytes((data/'manifest.json').read_bytes())
    with (out/'history.csv').open('w',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=history[0].keys())
        writer.writeheader()
        writer.writerows(history)
    return selection


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--data',default='data/synthetic_segmentation')
    p.add_argument('--out',default='artifacts/synthetic_segmentation')
    p.add_argument('--epochs',type=int,default=40)
    p.add_argument('--seed',type=int,default=42)
    a=p.parse_args()
    run(a.data,a.out,a.epochs,a.seed)
