import argparse
from .data import generate

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--out',default='data/synthetic_segmentation')
    parser.add_argument('--seed',type=int,default=42)
    args = parser.parse_args()
    m = generate(args.out,args.seed)
    print({k:len(v) for k,v in m['splits'].items()})
