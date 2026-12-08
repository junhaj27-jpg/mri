import numpy as np
from utils.tumor_analysis import find_bright_candidate_mask


def overlap(prediction,truth):
    p,t=np.asarray(prediction,dtype=bool),np.asarray(truth,dtype=bool)
    if p.shape != t.shape:
        raise ValueError('Prediction and truth shapes differ')
    a,b=int(p.sum()),int(t.sum())
    intersection=int((p&t).sum())
    if a+b == 0:
        return {'dice':1.,'iou':1.}
    return {'dice':2*intersection/(a+b),'iou':intersection/(a+b-intersection)}


def baseline(images,percentile):
    return np.stack([find_bright_candidate_mask(s,percentile=percentile,min_area_px=8) for s in images])


def summarize(volumes,predictions):
    rows=[dict(volume_id=v['volume_id'],condition=v['condition'],**overlap(p,v['masks'])) for v,p in zip(volumes,predictions)]
    slices=[overlap(p[i],v['masks'][i]) for v,p in zip(volumes,predictions) for i in range(len(p))]
    positive=[overlap(p[i],v['masks'][i]) for v,p in zip(volumes,predictions) for i in range(len(p)) if v['masks'][i].any()]
    average=lambda data:{k:float(np.mean([r[k] for r in data])) for k in ['dice','iou']} if data else None
    return {'macro_volume':average(rows),'macro_slice_all':average(slices),'macro_slice_positive_truth':average(positive),
            'macro_volume_positive_truth':average([r for r,v in zip(rows,volumes) if v['masks'].any()]),
            'pooled_voxel':overlap(np.concatenate(predictions),np.concatenate([v['masks'] for v in volumes])),
            'by_condition':{c:average([r for r in rows if r['condition']==c]) for c in sorted({r['condition'] for r in rows})},
            'volumes':len(volumes),'slices':len(slices),'positive_truth_slices':len(positive),
            'empty_truth_slices':len(slices)-len(positive),'empty_truth_volumes':sum(not v['masks'].any() for v in volumes),
            'per_volume':rows}
