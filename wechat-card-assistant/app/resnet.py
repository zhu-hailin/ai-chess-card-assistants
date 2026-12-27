# Adapted for CPU inference from godmoves/perfectdou eaf0436, Apache 2.0.
# See baselines/resnet/LICENSE. Uses the evaluation protocol's fixed bidding features.
import numpy as np
import torch
import torch.nn.functional as F
from torch import nn
from douzero.env.env import _cards2array, _get_one_hot_array


def inputs(info):
    positions = ('landlord', 'landlord_up', 'landlord_down')
    left = np.concatenate([_get_one_hot_array(info.num_cards_left_dict[p], n)
                           for p,n in zip(positions, (20,17,17))])
    rows = [left, _cards2array(info.player_hand_cards), _cards2array(info.other_hand_cards),
            _cards2array(info.three_landlord_cards), *(_cards2array(info.played_cards[p]) for p in positions)]
    history = info.card_play_action_seq[-32:][::-1]
    z = np.full((len(info.legal_actions),40,54), -1, dtype=np.float32)
    z[:,0] = [_cards2array(move) for move in info.legal_actions]
    z[:,1:8] = rows
    if history:
        z[:,-len(history):] = [_cards2array(move) for move in history]
    x = torch.tensor([1,.5,1, 1,1,1, 1,1,-4, 1,1,1, 1,1,1])
    return torch.from_numpy(z), x.expand(len(z),-1)


class BasicBlock(nn.Module):
    expansion = 1

    def __init__(self, in_planes, planes, stride=1):
        super(BasicBlock, self).__init__()
        self.conv1 = nn.Conv1d(in_planes, planes, kernel_size=(3,),
                               stride=(stride,), padding=1, bias=False)
        self.bn1 = nn.BatchNorm1d(planes)
        self.conv2 = nn.Conv1d(planes, planes, kernel_size=(3,),
                               stride=(1,), padding=1, bias=False)
        self.bn2 = nn.BatchNorm1d(planes)
        self.shortcut = nn.Sequential()
        # 经过处理后的x要与x的维度相同(尺寸和深度)
        # 如果不相同，需要添加卷积+BN来变换为同一维度
        if stride != 1 or in_planes != self.expansion * planes:
            self.shortcut = nn.Sequential(
                nn.Conv1d(in_planes, self.expansion * planes,
                          kernel_size=(1,), stride=(stride,), bias=False),
                nn.BatchNorm1d(self.expansion * planes)
            )

    def forward(self, x):
        out = F.relu(self.bn1(self.conv1(x)))
        out = self.bn2(self.conv2(out))
        out += self.shortcut(x)
        out = F.relu(out)
        return out

class ResnetModel(nn.Module):
    def __init__(self):
        super().__init__()
        self.in_planes = 80
        #input 1*54*41
        self.conv1 = nn.Conv1d(40, 80, kernel_size=(3,),
                               stride=(2,), padding=1, bias=False) #1*27*80

        self.bn1 = nn.BatchNorm1d(80)

        self.layer1 = self._make_layer(BasicBlock, 80, 2, stride=2)#1*14*80
        self.layer2 = self._make_layer(BasicBlock, 160, 2, stride=2)#1*7*160
        self.layer3 = self._make_layer(BasicBlock, 320, 2, stride=2)#1*4*320
        # self.layer4 = self._make_layer(block, 512, num_blocks[3], stride=2)
        self.linear1 = nn.Linear(320 * BasicBlock.expansion * 4 + 15 * 4, 1024)
        self.linear2 = nn.Linear(1024, 512)
        self.linear3 = nn.Linear(512, 256)
        self.linear4 = nn.Linear(256, 1)

    def _make_layer(self, block, planes, num_blocks, stride):
        strides = [stride] + [1] * (num_blocks - 1)
        layers = []
        for stride in strides:
            layers.append(block(self.in_planes, planes, stride))
            self.in_planes = planes * block.expansion
        return nn.Sequential(*layers)

    def forward(self, z, x):
        out = F.relu(self.bn1(self.conv1(z)))
        out = self.layer1(out)
        out = self.layer2(out)
        out = self.layer3(out)
        out = out.flatten(1,2)
        out = torch.cat([x,x,x,x,out], dim=-1)
        out = F.leaky_relu_(self.linear1(out))
        out = F.leaky_relu_(self.linear2(out))
        out = F.leaky_relu_(self.linear3(out))
        out = F.leaky_relu_(self.linear4(out))
        return out
