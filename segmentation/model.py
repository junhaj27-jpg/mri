import torch
from torch import nn

VERSION = 'synthetic-roi-unet2d-1.0.0'


def block(a,b):
    return nn.Sequential(nn.Conv2d(a,b,3,padding=1),nn.ReLU(),nn.Conv2d(b,b,3,padding=1),nn.ReLU())


class TinyUNet(nn.Module):
    def __init__(self,base=8):
        super().__init__()
        self.enc1=block(1,base)
        self.enc2=block(base,base*2)
        self.center=block(base*2,base*4)
        self.pool=nn.MaxPool2d(2)
        self.up2=nn.ConvTranspose2d(base*4,base*2,2,stride=2)
        self.dec2=block(base*4,base*2)
        self.up1=nn.ConvTranspose2d(base*2,base,2,stride=2)
        self.dec1=block(base*2,base)
        self.out=nn.Conv2d(base,1,1)

    def forward(self,x):
        a=self.enc1(x)
        b=self.enc2(self.pool(a))
        c=self.center(self.pool(b))
        d=self.dec2(torch.cat([self.up2(c),b],dim=1))
        return self.out(self.dec1(torch.cat([self.up1(d),a],dim=1)))
