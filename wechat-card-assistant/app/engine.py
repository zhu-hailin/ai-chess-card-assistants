# Adapted from HuanLeDouDiZhu-AI web_app.py, Apache 2.0.
from collections import Counter
from pathlib import Path

import torch
import resnet

from douzero.dmc.models import model_dict
from douzero.env import move_detector as md
from douzero.env import move_selector as ms
from douzero.env.env import deck as FULL_DECK
from douzero.env.env import get_obs
from douzero.env.game import InfoSet, bombs
from douzero.env.move_generator import MovesGener
BASE_DIR = Path(__file__).resolve().parent
BASELINES_DIR = BASE_DIR / "baselines"
ENV_TO_STR = {
    3: "3", 4: "4", 5: "5", 6: "6", 7: "7",
    8: "8", 9: "9", 10: "10", 11: "J", 12: "Q",
    13: "K", 14: "A", 17: "2", 20: "小王", 30: "大王",
}

POSITIONS = ["landlord", "landlord_down", "landlord_up"]

MOVE_TYPE_NAMES = {
    md.TYPE_0_PASS: "不出 / 过",
    md.TYPE_1_SINGLE: "单张",
    md.TYPE_2_PAIR: "对子",
    md.TYPE_3_TRIPLE: "三不带",
    md.TYPE_4_BOMB: "炸弹",
    md.TYPE_5_KING_BOMB: "王炸",
    md.TYPE_6_3_1: "三带一",
    md.TYPE_7_3_2: "三带一对",
    md.TYPE_8_SERIAL_SINGLE: "顺子",
    md.TYPE_9_SERIAL_PAIR: "连对",
    md.TYPE_10_SERIAL_TRIPLE: "飞机(不带)",
    md.TYPE_11_SERIAL_3_1: "飞机带单",
    md.TYPE_12_SERIAL_3_2: "飞机带对",
    md.TYPE_13_4_2: "四带二单",
    md.TYPE_14_4_22: "四带二对",
    md.TYPE_15_WRONG: "非法牌型",
}


def format_cards_text(cards):
    if not cards:
        return "不出 / 过"
    sorted_cards = sorted(cards)
    return " ".join(ENV_TO_STR.get(c, str(c)) for c in sorted_cards)


def describe_move(cards):
    if not cards:
        return "不出 / 过"
    sorted_cards = sorted(cards)
    info = md.get_move_type(sorted_cards)
    mtype = info.get("type", md.TYPE_15_WRONG)
    type_name = MOVE_TYPE_NAMES.get(mtype, "牌型")
    if mtype == md.TYPE_5_KING_BOMB:
        return "王炸 (小王 大王)"
    return f"{type_name} · {format_cards_text(sorted_cards)}"


def get_legal_actions(hand_cards, rival_move):
    """Return all legal moves (sorted lists of env card ints) for hand_cards against rival_move."""
    hand = sorted(hand_cards)
    rival_move = sorted(rival_move) if rival_move else []
    mg = MovesGener(hand)

    rival_type = md.get_move_type(rival_move)
    rival_move_type = rival_type["type"]
    rival_move_len = rival_type.get("len", 1)
    moves = []

    if rival_move_type == md.TYPE_0_PASS:
        moves = mg.gen_moves()
    elif rival_move_type == md.TYPE_1_SINGLE:
        moves = ms.filter_type_1_single(mg.gen_type_1_single(), rival_move)
    elif rival_move_type == md.TYPE_2_PAIR:
        moves = ms.filter_type_2_pair(mg.gen_type_2_pair(), rival_move)
    elif rival_move_type == md.TYPE_3_TRIPLE:
        moves = ms.filter_type_3_triple(mg.gen_type_3_triple(), rival_move)
    elif rival_move_type == md.TYPE_4_BOMB:
        moves = ms.filter_type_4_bomb(
            mg.gen_type_4_bomb() + mg.gen_type_5_king_bomb(), rival_move
        )
    elif rival_move_type == md.TYPE_5_KING_BOMB:
        moves = []
    elif rival_move_type == md.TYPE_6_3_1:
        moves = ms.filter_type_6_3_1(mg.gen_type_6_3_1(), rival_move)
    elif rival_move_type == md.TYPE_7_3_2:
        moves = ms.filter_type_7_3_2(mg.gen_type_7_3_2(), rival_move)
    elif rival_move_type == md.TYPE_8_SERIAL_SINGLE:
        moves = ms.filter_type_8_serial_single(
            mg.gen_type_8_serial_single(repeat_num=rival_move_len), rival_move
        )
    elif rival_move_type == md.TYPE_9_SERIAL_PAIR:
        moves = ms.filter_type_9_serial_pair(
            mg.gen_type_9_serial_pair(repeat_num=rival_move_len), rival_move
        )
    elif rival_move_type == md.TYPE_10_SERIAL_TRIPLE:
        moves = ms.filter_type_10_serial_triple(
            mg.gen_type_10_serial_triple(repeat_num=rival_move_len), rival_move
        )
    elif rival_move_type == md.TYPE_11_SERIAL_3_1:
        moves = ms.filter_type_11_serial_3_1(
            mg.gen_type_11_serial_3_1(repeat_num=rival_move_len), rival_move
        )
    elif rival_move_type == md.TYPE_12_SERIAL_3_2:
        moves = ms.filter_type_12_serial_3_2(
            mg.gen_type_12_serial_3_2(repeat_num=rival_move_len), rival_move
        )
    elif rival_move_type == md.TYPE_13_4_2:
        moves = ms.filter_type_13_4_2(mg.gen_type_13_4_2(), rival_move)
    elif rival_move_type == md.TYPE_14_4_22:
        moves = ms.filter_type_14_4_22(mg.gen_type_14_4_22(), rival_move)

    if rival_move_type not in (md.TYPE_0_PASS, md.TYPE_4_BOMB, md.TYPE_5_KING_BOMB):
        moves = moves + mg.gen_type_4_bomb() + mg.gen_type_5_king_bomb()

    if len(rival_move) != 0:
        moves = moves + [[]]

    dedup = []
    seen = set()
    for m in moves:
        sm = sorted(m)
        key = tuple(sm)
        if key not in seen:
            seen.add(key)
            dedup.append(sm)
    return dedup


def finish_plan(info, preferred):
    """Search at most two unanswerable plays followed by a legal final hand."""
    hand=info.player_hand_cards
    if hand and hand in info.legal_actions:
        return [hand]
    if len(hand)>10 or not hand:
        return []
    me=info.player_position
    if info.last_move and me!='landlord' and info.last_pid!='landlord':
        return []
    left=info.num_cards_left_dict
    unseen=info.other_hand_cards
    if len(unseen)!=sum(left[p] for p in POSITIONS if p!=me):
        return []
    limit=max(left[p] for p in POSITIONS if p!=me)
    safe={}

    def holds(move):
        key=tuple(move)
        if key not in safe:
            # Pool both other hands. Even the most favourable split must fail to beat us.
            kind=md.get_move_type(move)['type']
            if kind in (md.TYPE_11_SERIAL_3_1,md.TYPE_12_SERIAL_3_2,md.TYPE_15_WRONG):
                return False
            safe[key]=not any(reply and len(reply)<=limit for reply in get_legal_actions(unseen,move))
        return safe[key]

    def search(cards,actions,depth):
        if cards in actions:
            return [cards]
        if depth==0:
            return []
        for move in sorted(actions,key=lambda a:(a!=preferred,-len(a))):
            if not move or not holds(move):
                continue
            rest=sorted((Counter(cards)-Counter(move)).elements())
            tail=search(rest,get_legal_actions(rest,[]),depth-1)
            if tail:
                return [move]+tail
        return []

    return search(hand,info.legal_actions,2)


class Advisor:
    def build_infoset(self, payload):
        position = payload["position"]
        hand_cards = sorted(int(c) for c in payload["hand_cards"])
        action_seq = [[int(c) for c in a] for a in payload.get("action_seq", [])]

        # Determine rival_move (last non-pass move unless two consecutive passes)
        rival_move = []
        if len(action_seq) >= 1:
            if len(action_seq[-1]) > 0:
                rival_move = sorted(action_seq[-1])
            elif len(action_seq) >= 2 and len(action_seq[-2]) > 0:
                rival_move = sorted(action_seq[-2])

        # Override rival_move explicitly if provided (e.g. mid-game or custom endgame)
        if payload.get("override_last_move") is not None and len(action_seq) == 0:
            rival_move = sorted(int(c) for c in payload["override_last_move"])

        legal_actions = get_legal_actions(hand_cards, rival_move)

        played_cards = {
            pos: sorted(int(c) for c in payload.get("played_cards", {}).get(pos, []))
            for pos in POSITIONS
        }
        last_move_dict = {
            pos: sorted(int(c) for c in payload.get("last_move_dict", {}).get(pos, []))
            for pos in POSITIONS
        }

        # Compute other_hand_cards: either provided directly, or remaining cards in 54-card deck
        if payload.get("other_hand_cards") is not None:
            other_hand_cards = sorted(int(c) for c in payload["other_hand_cards"])
        else:
            counter = Counter(FULL_DECK)
            for c in hand_cards:
                if counter[c] > 0:
                    counter[c] -= 1
            for pos in POSITIONS:
                for c in played_cards[pos]:
                    if counter[c] > 0:
                        counter[c] -= 1
            other_hand_cards = []
            for c in sorted(counter.keys()):
                other_hand_cards.extend([c] * counter[c])

        # Clamp num_cards_left_dict to DouZero's one-hot bounds
        raw_left = payload.get("num_cards_left_dict", {})
        num_left = {
            "landlord": max(1, min(20, int(raw_left.get("landlord", 20)))),
            "landlord_up": max(1, min(17, int(raw_left.get("landlord_up", 17)))),
            "landlord_down": max(1, min(17, int(raw_left.get("landlord_down", 17)))),
        }
        num_left[position] = max(
            1, min(20 if position == "landlord" else 17, len(hand_cards))
        )

        # Last two moves formatted the same way as GameEnv.get_last_two_moves()
        last_two = [[], []]
        for mv in action_seq[-2:]:
            last_two.insert(0, mv)
            last_two = last_two[:2]
        if len(action_seq) == 0 and rival_move:
            last_two = [rival_move, []]

        three_landlord_cards = sorted(int(c) for c in payload.get("three_landlord_cards", []))
        bomb_num = max(0, min(14, int(payload.get("bomb_num", 0))))
        last_pid = payload.get("last_pid", "landlord")

        infoset = InfoSet(position)
        infoset.player_hand_cards = hand_cards
        infoset.other_hand_cards = other_hand_cards
        infoset.legal_actions = legal_actions
        infoset.num_cards_left_dict = num_left
        infoset.three_landlord_cards = three_landlord_cards
        infoset.card_play_action_seq = action_seq if action_seq else ([rival_move] if rival_move else [])
        infoset.last_move = rival_move
        infoset.last_two_moves = last_two
        infoset.last_move_dict = last_move_dict
        infoset.played_cards = played_cards
        infoset.last_pid = last_pid
        infoset.bomb_num = bomb_num
        infoset.all_handcards = {}
        return infoset

    def __init__(self):
        torch.set_num_threads(2)
        self.models = {}
        self.scoring = {}
        self.residual = {}
        for pos in POSITIONS:
            model = model_dict[pos]()
            path = BASELINES_DIR / 'douzero_WP' / (pos + '.ckpt')
            model.load_state_dict(torch.load(path, map_location='cpu', weights_only=True))
            self.models[pos] = model.eval()
            adp = model_dict[pos]()
            path = BASELINES_DIR / "douzero_ADP" / (pos + ".ckpt")
            adp.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            self.scoring[pos] = adp.eval()
            net = resnet.ResnetModel()
            path = BASELINES_DIR / "resnet" / (pos + ".ckpt")
            net.load_state_dict(torch.load(path, map_location="cpu", weights_only=True))
            self.residual[pos] = net.eval()

    @torch.inference_mode()
    def evaluate(self, payload, strategy="WP"):
        info = self.build_infoset(payload)
        if strategy == "ResNet":
            z,x = resnet.inputs(info)
            net = self.residual[info.player_position]
            scores = torch.cat([net(a,b) for a,b in zip(z.split(128),x.split(128))]).flatten()*8
            index = scores.argmax().item()
            return info.legal_actions[index], info.last_move, scores[index].item()
        obs = get_obs(info)
        z, x = (torch.from_numpy(obs[k]).float() for k in ('z_batch','x_batch'))
        models = {"ADP":self.scoring,"WP":self.models}[strategy]
        scores = models[info.player_position](z, x, return_value=True)['values']
        index=scores.argmax().item()
        return info.legal_actions[index], info.last_move, scores.flatten()[index].item()

    def best(self, payload, strategy="WP"):
        move, rival, _ = self.evaluate(payload,strategy)
        return move, rival

    def reviewed_best(self, payload, strategy):
        move,rival=self.best(payload,strategy)
        if strategy!='ResNet' or move or not rival:
            return move,rival,False
        last=payload['last_pid']
        enemy=(last=='landlord') != (payload['position']=='landlord')
        if not enemy or not 1<=payload['num_cards_left_dict'][last]<=4:
            return move,rival,False
        # A pass gives a short-handed opponent a chance to go out on the next lead.
        wp,_=self.best(payload,'WP')
        if wp and self.best(payload,'ADP')[0]==wp:
            return wp,rival,True
        return move,rival,False

    def recommend(self,payload,strategy):
        move,rival,reviewed=self.reviewed_best(payload,strategy)
        hand=payload['hand_cards']
        if len(hand)<=10 or md.get_move_type(sorted(hand))['type']!=md.TYPE_15_WRONG:
            plan=finish_plan(self.build_infoset(payload),move)
            if plan:
                return plan[0],rival,'一手走完' if len(plan)==1 else '再出 '+' → '.join(
                    format_cards_text(step) for step in plan[1:])
        return move,rival,'WP、ADP 复核' if reviewed else ''
