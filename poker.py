#!/usr/bin/env python3
"""
♠ TERMINAL POKER ♠
Texas Hold'em CLI — with Rich UI, AI personalities, tournament mode, stats & more.

Requirements:
    pip install rich

Run:
    python poker.py
"""

import os
import sys
import json
import time
import math
import random
import itertools
import pickle
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum, auto
from pathlib import Path
from typing import Optional

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.columns import Columns
    from rich.prompt import Prompt, IntPrompt, Confirm
    from rich.rule import Rule
    from rich import box
    from rich.padding import Padding
    from rich.align import Align
    from rich.live import Live
    from rich.style import Style
    from rich.markup import escape
except ImportError:
    print("Missing dependency: pip install rich")
    sys.exit(1)

console = Console()

# ─────────────────────────────────────────────
# SETTINGS
# ─────────────────────────────────────────────

SETTINGS_FILE = Path("poker_settings.json")
SAVE_FILE = Path("poker_save.pkl")
HISTORY_FILE = Path("poker_history.json")

DEFAULT_SETTINGS = {
    "num_ai": 5,
    "starting_chips": 5000,
    "small_blind": 25,
    "big_blind": 50,
    "max_rebuys": 0,          # 0 = tournament (no rebuy)
    "blind_increase_hands": 10,
    "blind_increase_pct": 50,
    "ai_think_delay": 0.6,
    "dramatic_pause": 0.8,
    "show_win_odds": True,
    "show_action_log": True,
    "show_ascii_cards": True,
    "ai_personalities": ["TAG", "LAG", "Station", "Maniac"],
}

def load_settings() -> dict:
    if SETTINGS_FILE.exists():
        try:
            with open(SETTINGS_FILE) as f:
                s = json.load(f)
                merged = DEFAULT_SETTINGS.copy()
                merged.update(s)
                return merged
        except Exception:
            pass
    return DEFAULT_SETTINGS.copy()

def save_settings(s: dict):
    with open(SETTINGS_FILE, "w") as f:
        json.dump(s, f, indent=2)

# ─────────────────────────────────────────────
# CARDS & DECK
# ─────────────────────────────────────────────

SUITS = ["♠", "♥", "♦", "♣"]
RANKS = ["2", "3", "4", "5", "6", "7", "8", "9", "T", "J", "Q", "K", "A"]
RANK_VAL = {r: i for i, r in enumerate(RANKS, 2)}

SUIT_COLOR = {"♠": "white", "♥": "red", "♦": "red", "♣": "white"}

ASCII_TOP    = "┌─────┐"
ASCII_BOT    = "└─────┘"
ASCII_BACK   = "│░░░░░│"

def card_ascii(rank: str, suit: str, hidden=False) -> list[str]:
    if hidden:
        return [ASCII_TOP, ASCII_BACK, ASCII_BACK, ASCII_BACK, ASCII_BOT]
    r = rank.ljust(2)
    b = suit.rjust(2)
    return [
        ASCII_TOP,
        f"│{r}   │",
        f"│  {suit}  │",
        f"│   {b}│",
        ASCII_BOT,
    ]

def render_cards_ascii(cards: list, hidden_indices: set = None) -> str:
    if not cards:
        return ""
    hidden_indices = hidden_indices or set()
    rows = [[] for _ in range(5)]
    for i, (rank, suit) in enumerate(cards):
        lines = card_ascii(rank, suit, hidden=(i in hidden_indices))
        for j, line in enumerate(lines):
            rows[j].append(line)
    return "\n".join("  ".join(r) for r in rows)

def rich_card(rank: str, suit: str, hidden=False) -> Text:
    if hidden:
        return Text("🂠 ", style="dim")
    color = SUIT_COLOR[suit]
    return Text(f"{rank}{suit} ", style=color)

def rich_cards(cards: list, hidden_indices: set = None) -> Text:
    hidden_indices = hidden_indices or set()
    t = Text()
    for i, (rank, suit) in enumerate(cards):
        t.append_text(rich_card(rank, suit, hidden=(i in hidden_indices)))
    return t

def new_deck() -> list:
    deck = [(r, s) for s in SUITS for r in RANKS]
    random.shuffle(deck)
    return deck

# ─────────────────────────────────────────────
# HAND EVALUATION
# ─────────────────────────────────────────────

class HandRank(Enum):
    HIGH_CARD      = 0
    ONE_PAIR       = 1
    TWO_PAIR       = 2
    THREE_OF_KIND  = 3
    STRAIGHT       = 4
    FLUSH          = 5
    FULL_HOUSE     = 6
    FOUR_OF_KIND   = 7
    STRAIGHT_FLUSH = 8
    ROYAL_FLUSH    = 9

HAND_NAMES = {
    HandRank.HIGH_CARD:      "High Card",
    HandRank.ONE_PAIR:       "One Pair",
    HandRank.TWO_PAIR:       "Two Pair",
    HandRank.THREE_OF_KIND:  "Three of a Kind",
    HandRank.STRAIGHT:       "Straight",
    HandRank.FLUSH:          "Flush",
    HandRank.FULL_HOUSE:     "Full House",
    HandRank.FOUR_OF_KIND:   "Four of a Kind",
    HandRank.STRAIGHT_FLUSH: "Straight Flush",
    HandRank.ROYAL_FLUSH:    "Royal Flush",
}

def evaluate_hand(cards: list) -> tuple:
    """Returns (HandRank, [tiebreaker values...]) for a 5–7 card list."""
    best = None
    for combo in itertools.combinations(cards, 5):
        score = _score5(list(combo))
        if best is None or _score_gt(score, best):
            best = score
    return best

def _score_gt(a: tuple, b: tuple) -> bool:
    if a[0].value != b[0].value:
        return a[0].value > b[0].value
    for v1, v2 in zip(a[1], b[1]):
        if v1 != v2:
            return v1 > v2
    return False

def _score5(cards: list) -> tuple:
    ranks = sorted([RANK_VAL[r] for r, _ in cards], reverse=True)
    suits = [s for _, s in cards]
    is_flush = len(set(suits)) == 1
    is_straight, straight_high = _check_straight(ranks)

    counts = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1
    freq = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)
    groups = [v for _, v in freq]
    vals   = [k for k, _ in freq]

    if is_straight and is_flush:
        if straight_high == 14:
            return (HandRank.ROYAL_FLUSH, [straight_high])
        return (HandRank.STRAIGHT_FLUSH, [straight_high])
    if groups[0] == 4:
        return (HandRank.FOUR_OF_KIND, vals)
    if groups[0] == 3 and groups[1] == 2:
        return (HandRank.FULL_HOUSE, vals)
    if is_flush:
        return (HandRank.FLUSH, ranks)
    if is_straight:
        return (HandRank.STRAIGHT, [straight_high])
    if groups[0] == 3:
        return (HandRank.THREE_OF_KIND, vals)
    if groups[0] == 2 and groups[1] == 2:
        return (HandRank.TWO_PAIR, vals)
    if groups[0] == 2:
        return (HandRank.ONE_PAIR, vals)
    return (HandRank.HIGH_CARD, ranks)

def _check_straight(sorted_vals: list) -> tuple[bool, int]:
    unique = sorted(set(sorted_vals), reverse=True)
    for i in range(len(unique) - 4):
        window = unique[i:i+5]
        if window[0] - window[4] == 4 and len(window) == 5:
            return True, window[0]
    # Wheel: A-2-3-4-5
    if set([14, 2, 3, 4, 5]).issubset(set(unique)):
        return True, 5
    return False, 0

def compare_hands(h1: tuple, h2: tuple) -> int:
    """1 if h1 wins, -1 if h2 wins, 0 if tie."""
    r1, r2 = h1[0].value, h2[0].value
    if r1 != r2:
        return 1 if r1 > r2 else -1
    for v1, v2 in zip(h1[1], h2[1]):
        if v1 != v2:
            return 1 if v1 > v2 else -1
    return 0

def hand_name(score: tuple) -> str:
    return HAND_NAMES[score[0]]

# ─────────────────────────────────────────────
# WIN ODDS (Monte Carlo)
# ─────────────────────────────────────────────

def estimate_win_odds(hole: list, community: list, num_opponents: int, simulations=800) -> float:
    wins = 0
    deck = [c for c in new_deck() if c not in hole and c not in community]
    needed = 5 - len(community)
    for _ in range(simulations):
        random.shuffle(deck)
        idx = 0
        board = community + deck[idx:idx+needed]
        idx += needed
        my_score = evaluate_hand(hole + board)
        beat = True
        for _ in range(num_opponents):
            opp = [deck[idx], deck[idx+1]]
            idx += 2
            if idx + 2 > len(deck):
                break
            opp_score = evaluate_hand(opp + board)
            if compare_hands(opp_score, my_score) > 0:
                beat = False
                break
        if beat:
            wins += 1
    return wins / simulations

# ─────────────────────────────────────────────
# AI PERSONALITIES
# ─────────────────────────────────────────────

class Personality(Enum):
    TAG     = "TAG"
    LAG     = "LAG"
    STATION = "Station"
    MANIAC  = "Maniac"

AI_NAMES = [
    "Viktor", "Sophia", "Marcus", "Elena", "Dante",
    "Yuki", "Rex", "Lena", "Bruno", "Aria",
]

@dataclass
class AIProfile:
    personality: Personality
    aggression: float   # 0–1
    bluff_freq: float   # 0–1
    fold_thresh: float  # hand strength below which they fold (0–1)
    call_thresh: float  # below this they just call, above they raise

PROFILES = {
    Personality.TAG:     AIProfile(Personality.TAG,     0.65, 0.12, 0.35, 0.60),
    Personality.LAG:     AIProfile(Personality.LAG,     0.80, 0.28, 0.20, 0.45),
    Personality.STATION: AIProfile(Personality.STATION, 0.20, 0.03, 0.10, 0.80),
    Personality.MANIAC:  AIProfile(Personality.MANIAC,  0.95, 0.45, 0.08, 0.30),
}

# ─────────────────────────────────────────────
# PLAYER
# ─────────────────────────────────────────────

@dataclass
class Player:
    name: str
    chips: int
    is_human: bool = False
    personality: Optional[Personality] = None
    hole_cards: list = field(default_factory=list)
    bet: int = 0          # current street bet
    total_bet: int = 0    # total invested this hand
    folded: bool = False
    all_in: bool = False
    rebuys: int = 0
    # Stats
    hands_played: int = 0
    hands_won: int = 0
    total_winnings: int = 0
    biggest_pot: int = 0
    vpip: int = 0         # voluntarily put in pot
    pfr: int = 0          # preflop raise

    @property
    def is_active(self) -> bool:
        return not self.folded and not self.all_in and self.chips > 0

    @property
    def in_hand(self) -> bool:
        return not self.folded

    def profile(self) -> Optional[AIProfile]:
        if self.personality:
            return PROFILES[self.personality]
        return None

# ─────────────────────────────────────────────
# SIDE POT
# ─────────────────────────────────────────────

@dataclass
class SidePot:
    amount: int
    eligible: list  # list of player names

# ─────────────────────────────────────────────
# HAND HISTORY
# ─────────────────────────────────────────────

@dataclass
class HandRecord:
    hand_num: int
    timestamp: str
    players: list
    winner: str
    pot: int
    winning_hand: str
    community: list
    actions: list

def save_history(records: list):
    data = []
    for r in records:
        data.append({
            "hand": r.hand_num,
            "time": r.timestamp,
            "players": r.players,
            "winner": r.winner,
            "pot": r.pot,
            "winning_hand": r.winning_hand,
            "community": [f"{rank}{suit}" for rank, suit in r.community],
            "actions": r.actions,
        })
    with open(HISTORY_FILE, "w") as f:
        json.dump(data, f, indent=2)

# ─────────────────────────────────────────────
# GAME ENGINE
# ─────────────────────────────────────────────

class PokerGame:
    def __init__(self, settings: dict):
        self.settings = settings
        self.players: list[Player] = []
        self.deck: list = []
        self.community: list = []
        self.pot: int = 0
        self.side_pots: list[SidePot] = []
        self.hand_num: int = 0
        self.dealer_idx: int = 0
        self.action_log: list[str] = []
        self.hand_history: list[HandRecord] = []
        self.hand_actions: list[str] = []
        self.sb = settings["small_blind"]
        self.bb = settings["big_blind"]
        self._setup_players()

    def _setup_players(self):
        human = Player("You", self.settings["starting_chips"], is_human=True)
        self.players = [human]
        names = random.sample(AI_NAMES, min(self.settings["num_ai"], len(AI_NAMES)))
        perms = self.settings.get("ai_personalities", ["TAG", "LAG", "Station", "Maniac"])
        personalities = [Personality(p) for p in perms]
        for i, name in enumerate(names):
            p = personalities[i % len(personalities)]
            ai = Player(name, self.settings["starting_chips"], personality=p)
            self.players.append(ai)
        random.shuffle(self.players)

    # ── BLIND ESCALATION ──────────────────────
    def escalate_blinds(self):
        if self.settings["blind_increase_hands"] <= 0:
            return
        if self.hand_num % self.settings["blind_increase_hands"] == 0 and self.hand_num > 0:
            factor = 1 + self.settings["blind_increase_pct"] / 100
            self.sb = max(self.sb, int(self.sb * factor))
            self.bb = max(self.bb, int(self.bb * factor))
            console.print(f"\n[bold yellow]🔔 Blinds escalate! Now {self.sb}/{self.bb}[/bold yellow]")
            time.sleep(1)

    # ── DEAL ──────────────────────────────────
    def start_hand(self):
        self.hand_num += 1
        self.escalate_blinds()
        active = [p for p in self.players if p.chips > 0]
        if len(active) < 2:
            return False
        self.deck = new_deck()
        self.community = []
        self.pot = 0
        self.side_pots = []
        self.action_log = []
        self.hand_actions = []
        for p in self.players:
            p.hole_cards = []
            p.bet = 0
            p.total_bet = 0
            p.folded = (p.chips <= 0)
            p.all_in = False
        # Deal 2 hole cards
        for _ in range(2):
            for p in self.players:
                if not p.folded:
                    p.hole_cards.append(self.deck.pop())
        return True

    # ── BLINDS ────────────────────────────────
    def post_blinds(self) -> tuple[int, int]:
        active = [p for p in self.players if not p.folded]
        n = len(active)
        if n < 2:
            return 0, 1
        di = self.dealer_idx % n
        sb_idx = (di + 1) % n
        bb_idx = (di + 2) % n
        self._force_bet(active[sb_idx], self.sb)
        self._force_bet(active[bb_idx], self.bb)
        return sb_idx, bb_idx

    def _force_bet(self, player: Player, amount: int):
        amt = min(amount, player.chips)
        player.chips -= amt
        player.bet += amt
        player.total_bet += amt
        self.pot += amt
        if player.chips == 0:
            player.all_in = True

    # ── BETTING ROUND ─────────────────────────
    def betting_round(self, street: str, start_idx: int = 0) -> bool:
        """Returns False if hand should end early (everyone folded)."""
        active = [p for p in self.players if p.in_hand and not p.all_in]
        if len(active) <= 1:
            return True

        all_players = [p for p in self.players if p.in_hand]
        current_bet = max((p.bet for p in all_players), default=0)
        n = len(all_players)
        acted = set()
        i = start_idx % n

        while True:
            # Check if betting is over
            remaining = [p for p in all_players if not p.all_in and not p.folded]
            if not remaining:
                break
            all_called = all(
                p.bet == current_bet or p.all_in or p.folded
                for p in all_players
            )
            if all_called and len(acted) >= len(remaining):
                break

            p = all_players[i % n]
            i += 1
            if p.folded or p.all_in:
                continue
            if p.name in acted and p.bet == current_bet:
                continue

            to_call = current_bet - p.bet
            self._render_table(street, current_bet)

            if p.is_human:
                action, amount = self._human_action(p, to_call, current_bet, street)
            else:
                action, amount = self._ai_action(p, to_call, current_bet, street)

            acted.add(p.name)
            log_msg = self._apply_action(p, action, amount, to_call)
            self.action_log.append(log_msg)
            self.hand_actions.append(log_msg)
            if action in ("raise", "bet"):
                current_bet = p.bet
                acted = {p.name}  # others must act again

            still_in = [x for x in all_players if not x.folded]
            if len(still_in) == 1:
                return False  # everyone else folded

        return True

    def _apply_action(self, p: Player, action: str, amount: int, to_call: int) -> str:
        if action == "fold":
            p.folded = True
            return f"[dim]{p.name} folds[/dim]"
        elif action == "check":
            return f"[cyan]{p.name} checks[/cyan]"
        elif action == "call":
            amt = min(to_call, p.chips)
            p.chips -= amt
            p.bet += amt
            p.total_bet += amt
            self.pot += amt
            if p.chips == 0:
                p.all_in = True
                return f"[yellow]{p.name} calls {amt} (ALL IN)[/yellow]"
            return f"[green]{p.name} calls {amt}[/green]"
        elif action in ("raise", "bet"):
            p.chips -= amount
            p.bet += amount
            p.total_bet += amount
            self.pot += amount
            if p.chips == 0:
                p.all_in = True
                return f"[bold red]{p.name} raises to {p.bet} (ALL IN)[/bold red]"
            return f"[bold red]{p.name} raises to {p.bet}[/bold red]"
        elif action == "allin":
            amt = p.chips
            p.bet += amt
            p.total_bet += amt
            self.pot += amt
            p.chips = 0
            p.all_in = True
            return f"[bold magenta]{p.name} goes ALL IN ({amt})[/bold magenta]"
        return ""

    # ── HUMAN ACTION ──────────────────────────
    def _human_action(self, p: Player, to_call: int, current_bet: int, street: str) -> tuple:
        odds = None
        if self.settings["show_win_odds"]:
            opponents = [x for x in self.players if x.in_hand and not x.folded and x != p]
            odds = estimate_win_odds(p.hole_cards, self.community, len(opponents))

        console.print()
        panel_content = Text()
        # Show hole cards
        if self.settings["show_ascii_cards"] and p.hole_cards:
            ascii_art = render_cards_ascii(p.hole_cards)
            panel_content.append(ascii_art + "\n", style="bold")
        else:
            panel_content.append("Your hand: ")
            panel_content.append_text(rich_cards(p.hole_cards))
            panel_content.append("\n")

        # Score
        all_cards = p.hole_cards + self.community
        if len(all_cards) >= 5:
            score = evaluate_hand(all_cards)
            panel_content.append(f"Best hand: {hand_name(score)}\n", style="bold cyan")

        panel_content.append(f"Chips: ", style="dim")
        chip_color = "red" if p.chips < self.bb * 5 else "green"
        panel_content.append(f"{p.chips:,}", style=f"bold {chip_color}")
        panel_content.append(f"  |  Pot: ", style="dim")
        panel_content.append(f"{self.pot:,}", style="bold yellow")
        if odds is not None:
            panel_content.append(f"  |  Win odds: ", style="dim")
            color = "green" if odds > 0.5 else "yellow" if odds > 0.3 else "red"
            panel_content.append(f"{odds*100:.0f}%", style=f"bold {color}")
        panel_content.append(f"\n\nTo call: {to_call}", style="dim")

        console.print(Panel(panel_content, title="[bold green]♠ Your Turn[/bold green]", border_style="green"))

        options = []
        if to_call == 0:
            options.append("[C] Check")
        else:
            options.append(f"[C] Call {to_call}")
        options.append("[R] Raise")
        options.append("[A] All In")
        options.append("[F] Fold")
        console.print("  " + "   ".join(f"[bold]{o}[/bold]" for o in options))

        while True:
            choice = Prompt.ask("Action", default="c").strip().lower()
            if choice == "f":
                return "fold", 0
            elif choice == "c":
                if to_call == 0:
                    return "check", 0
                return "call", to_call
            elif choice == "a":
                return "allin", p.chips
            elif choice == "r":
                min_raise = max(self.bb, to_call * 2)
                max_raise = p.chips
                if max_raise <= to_call:
                    console.print("[red]Not enough chips to raise — going all in[/red]")
                    return "allin", p.chips
                try:
                    amt_str = Prompt.ask(f"Raise to (min {min_raise}, max {max_raise})")
                    total = int(amt_str)
                    if total < min_raise:
                        console.print(f"[red]Minimum raise is {min_raise}[/red]")
                        continue
                    if total > max_raise + p.bet:
                        total = max_raise + p.bet
                    raise_by = total - p.bet  # additional chips to put in
                    if raise_by <= 0:
                        continue
                    raise_by = min(raise_by, p.chips)
                    return "raise", raise_by
                except ValueError:
                    console.print("[red]Enter a number[/red]")
            else:
                console.print("[red]Invalid — use F/C/R/A[/red]")

    # ── AI ACTION ─────────────────────────────
    def _ai_action(self, p: Player, to_call: int, current_bet: int, street: str) -> tuple:
        time.sleep(self.settings["ai_think_delay"] * random.uniform(0.5, 1.5))
        profile = p.profile()
        if not profile:
            return "call", to_call

        # Hand strength estimation
        all_cards = p.hole_cards + self.community
        if len(all_cards) >= 5:
            score = evaluate_hand(all_cards)
            strength = score[0].value / 9.0
        else:
            # Preflop: estimate by high cards
            vals = sorted([RANK_VAL[r] for r, _ in p.hole_cards], reverse=True)
            strength = (vals[0] - 2) / 12.0 * 0.7 + (vals[1] - 2) / 12.0 * 0.3
            if p.hole_cards[0][0] == p.hole_cards[1][0]:
                strength = min(1.0, strength + 0.2)  # pair bonus

        # Bluff roll
        is_bluffing = random.random() < profile.bluff_freq
        if is_bluffing:
            effective_strength = min(1.0, strength + 0.35)
        else:
            effective_strength = strength

        # Pot pressure: if pot is huge relative to stack, be more conservative
        pot_ratio = self.pot / max(p.chips, 1)

        if effective_strength < profile.fold_thresh and not is_bluffing:
            if to_call == 0:
                return "check", 0
            if to_call < p.chips * 0.08:
                return "call", to_call
            return "fold", 0

        if to_call == 0:
            if effective_strength > profile.call_thresh and random.random() < profile.aggression:
                raise_size = int(self.pot * random.uniform(0.5, 1.2))
                raise_size = max(self.bb, min(raise_size, p.chips))
                if raise_size >= p.chips:
                    return "allin", p.chips
                return "bet", raise_size
            return "check", 0

        if effective_strength > profile.call_thresh and random.random() < profile.aggression:
            raise_total = p.bet + to_call + int(self.pot * random.uniform(0.4, 1.0))
            raise_by = raise_total - p.bet
            raise_by = max(self.bb, min(raise_by, p.chips))
            if raise_by >= p.chips:
                return "allin", p.chips
            return "raise", raise_by

        if to_call >= p.chips:
            if effective_strength > 0.3:
                return "allin", p.chips
            return "fold", 0

        return "call", to_call

    # ── COMMUNITY CARDS ───────────────────────
    def deal_community(self, n: int):
        self.deck.pop()  # burn
        for _ in range(n):
            self.community.append(self.deck.pop())

    # ── SHOWDOWN ──────────────────────────────
    def showdown(self) -> list[Player]:
        alive = [p for p in self.players if p.in_hand]
        if len(alive) == 1:
            return alive

        scored = []
        for p in alive:
            cards = p.hole_cards + self.community
            score = evaluate_hand(cards)
            scored.append((p, score))

        scored.sort(key=lambda x: (x[1][0].value, x[1][1]), reverse=True)

        # Show all hands
        console.print()
        console.print(Rule("[bold yellow]♠ SHOWDOWN ♠[/bold yellow]"))
        time.sleep(self.settings["dramatic_pause"])

        for p, score in scored:
            text = Text()
            if self.settings["show_ascii_cards"]:
                ascii_art = render_cards_ascii(p.hole_cards)
                console.print(f"\n[bold]{p.name}[/bold] — [cyan]{hand_name(score)}[/cyan]")
                console.print(ascii_art)
            else:
                text.append(f"{p.name}: ")
                text.append_text(rich_cards(p.hole_cards))
                text.append(f"  →  {hand_name(score)}", style="cyan")
                console.print(text)
            time.sleep(0.4)

        # Find winner(s)
        best_score = scored[0][1]
        winners = []
        for p, score in scored:
            if compare_hands(score, best_score) >= 0:
                winners.append(p)

        return winners

    # ── SIDE POT CALCULATION ──────────────────
    def calculate_side_pots(self) -> list[SidePot]:
        in_hand = [p for p in self.players if p.in_hand]
        bets = sorted(set(p.total_bet for p in in_hand))
        pots = []
        prev = 0
        for level in bets:
            amount = 0
            eligible = []
            for p in self.players:
                contrib = min(p.total_bet, level) - min(p.total_bet, prev)
                amount += contrib
                if p.in_hand and p.total_bet >= level:
                    eligible.append(p.name)
            if amount > 0:
                pots.append(SidePot(amount, eligible))
            prev = level
        return pots

    # ── AWARD POTS ────────────────────────────
    def award_pot(self, winners: list[Player], amount: int):
        share = amount // len(winners)
        remainder = amount % len(winners)
        for w in winners:
            w.chips += share
            w.hands_won += 1
            w.total_winnings += share
            if share > w.biggest_pot:
                w.biggest_pot = share
        winners[0].chips += remainder  # leftover to first winner

    # ── RENDER TABLE ──────────────────────────
    def _render_table(self, street: str, current_bet: int = 0):
        console.clear()
        console.print(Rule(f"[bold yellow]♠ Hand #{self.hand_num} — {street} ♠[/bold yellow]"))

        # Community cards
        if self.community:
            board = Text()
            board.append("Board: ", style="dim")
            board.append_text(rich_cards(self.community))
            if self.settings["show_ascii_cards"]:
                ascii_board = render_cards_ascii(self.community)
                console.print(Panel(ascii_board + f"\n\n{board}", title="[bold]Community Cards[/bold]", border_style="blue"))
            else:
                console.print(Panel(board, border_style="blue"))
        else:
            console.print(Panel("[dim]No community cards yet[/dim]", title="Community Cards", border_style="blue"))

        # Pot
        console.print(Align.center(f"[bold yellow]💰 POT: {self.pot:,}[/bold yellow]   [dim]Blinds: {self.sb}/{self.bb}[/dim]"))

        # Players table
        table = Table(box=box.ROUNDED, show_header=True, header_style="bold magenta")
        table.add_column("Player", style="bold", width=12)
        table.add_column("Chips", justify="right", width=10)
        table.add_column("Bet", justify="right", width=8)
        table.add_column("Status", width=14)
        table.add_column("Cards", width=16)
        table.add_column("Type", width=10)

        for p in self.players:
            if p.folded and p.chips <= 0:
                continue
            chip_color = "red" if p.chips < self.bb * 5 else "yellow" if p.chips < self.bb * 20 else "green"
            status = "[dim]folded[/dim]" if p.folded else "[bold green]active[/bold green]" if not p.all_in else "[bold magenta]ALL IN[/bold magenta]"
            if p.is_human:
                cards_display = rich_cards(p.hole_cards)
            else:
                cards_display = Text("🂠 🂠 ", style="dim") if not p.folded else Text("—", style="dim")
            ptype = "👤 You" if p.is_human else (p.personality.value if p.personality else "AI")
            table.add_row(
                p.name,
                f"[{chip_color}]{p.chips:,}[/{chip_color}]",
                str(p.bet) if p.bet > 0 else "—",
                status,
                cards_display,
                ptype,
            )
        console.print(table)

        # Action log
        if self.settings["show_action_log"] and self.action_log:
            log_text = "\n".join(self.action_log[-6:])
            console.print(Panel(log_text, title="[dim]Action Log[/dim]", border_style="dim", padding=(0, 1)))

    # ── FULL HAND ─────────────────────────────
    def play_hand(self) -> bool:
        if not self.start_hand():
            return False

        active = [p for p in self.players if not p.folded]
        for p in active:
            p.hands_played += 1

        # Blinds
        sb_idx, bb_idx = self.post_blinds()
        active = [p for p in self.players if p.in_hand]
        n = len(active)
        start = (bb_idx + 1) % n

        # Pre-flop
        self._render_table("Pre-Flop")
        time.sleep(0.3)
        cont = self.betting_round("Pre-Flop", start)

        if cont and sum(1 for p in self.players if p.in_hand) > 1:
            # Flop
            self.deal_community(3)
            self._reset_bets()
            self._render_table("Flop")
            time.sleep(self.settings["dramatic_pause"])
            cont = self.betting_round("Flop", 0)

        if cont and sum(1 for p in self.players if p.in_hand) > 1:
            # Turn
            self.deal_community(1)
            self._reset_bets()
            self._render_table("Turn")
            time.sleep(self.settings["dramatic_pause"])
            cont = self.betting_round("Turn", 0)

        if cont and sum(1 for p in self.players if p.in_hand) > 1:
            # River
            self.deal_community(1)
            self._reset_bets()
            self._render_table("River")
            time.sleep(self.settings["dramatic_pause"])
            self.betting_round("River", 0)

        # Showdown / award
        in_hand = [p for p in self.players if p.in_hand]
        if len(in_hand) == 1:
            winner = in_hand[0]
            winner.chips += self.pot
            winner.hands_won += 1
            winner.total_winnings += self.pot
            console.print(f"\n[bold green]{winner.name} wins {self.pot:,} chips![/bold green]")
            winners = [winner]
            winning_hand = "Everyone folded"
        else:
            # Side pots
            side_pots = self.calculate_side_pots()
            all_in_players = [p for p in self.players if p.in_hand]
            winners = self.showdown()
            if side_pots:
                for sp in side_pots:
                    eligible_winners = [w for w in winners if w.name in sp.eligible]
                    if not eligible_winners:
                        # Give to best eligible player
                        scored = []
                        for p in self.players:
                            if p.name in sp.eligible and p.in_hand:
                                score = evaluate_hand(p.hole_cards + self.community)
                                scored.append((p, score))
                        scored.sort(key=lambda x: (x[1][0].value, x[1][1]), reverse=True)
                        eligible_winners = [scored[0][0]] if scored else winners[:1]
                    self.award_pot(eligible_winners, sp.amount)
            else:
                self.award_pot(winners, self.pot)

            winning_hand = hand_name(evaluate_hand(winners[0].hole_cards + self.community))

        # Save hand record
        record = HandRecord(
            hand_num=self.hand_num,
            timestamp=datetime.now().isoformat(),
            players=[p.name for p in self.players if not p.chips <= 0 or p in winners],
            winner=", ".join(w.name for w in winners),
            pot=self.pot,
            winning_hand=winning_hand,
            community=self.community[:],
            actions=self.hand_actions[:],
        )
        self.hand_history.append(record)
        save_history(self.hand_history)

        # Winner announcement
        console.print()
        for w in winners:
            console.print(Panel(
                f"[bold yellow]{w.name}[/bold yellow] wins [bold green]{self.pot // len(winners):,}[/bold green] chips!\n[cyan]{winning_hand}[/cyan]",
                border_style="yellow",
                title="🏆 Winner!",
            ))
        time.sleep(self.settings["dramatic_pause"] * 1.5)

        # Eliminate busted AI
        for p in self.players:
            if p.chips <= 0 and not p.is_human:
                console.print(f"[red]{p.name} is eliminated![/red]")
                p.folded = True
            elif p.chips <= 0 and p.is_human:
                if self.settings["max_rebuys"] > 0 and p.rebuys < self.settings["max_rebuys"]:
                    if Confirm.ask(f"You're busted! Rebuy for {self.settings['starting_chips']:,} chips?"):
                        p.chips = self.settings["starting_chips"]
                        p.rebuys += 1
                else:
                    return False  # game over

        self.dealer_idx += 1
        return True

    def _reset_bets(self):
        for p in self.players:
            p.bet = 0

    # ── STATS SCREEN ──────────────────────────
    def show_stats(self):
        console.clear()
        console.print(Rule("[bold cyan]📊 Session Statistics[/bold cyan]"))
        table = Table(box=box.ROUNDED, header_style="bold magenta")
        table.add_column("Player", style="bold")
        table.add_column("Chips", justify="right")
        table.add_column("Hands Won", justify="right")
        table.add_column("Hands Played", justify="right")
        table.add_column("Win Rate", justify="right")
        table.add_column("Total Won", justify="right")
        table.add_column("Biggest Pot", justify="right")

        for p in sorted(self.players, key=lambda x: x.chips, reverse=True):
            wr = f"{p.hands_won/max(p.hands_played,1)*100:.0f}%" if p.hands_played > 0 else "—"
            table.add_row(
                ("👤 " if p.is_human else "") + p.name,
                f"{p.chips:,}",
                str(p.hands_won),
                str(p.hands_played),
                wr,
                f"{p.total_winnings:,}",
                f"{p.biggest_pot:,}",
            )
        console.print(table)
        Prompt.ask("\n[dim]Press Enter to continue[/dim]")

    # ── SAVE / LOAD ───────────────────────────
    def save_game(self):
        with open(SAVE_FILE, "wb") as f:
            pickle.dump(self, f)
        console.print("[green]Game saved.[/green]")

    @staticmethod
    def load_game() -> Optional["PokerGame"]:
        if SAVE_FILE.exists():
            try:
                with open(SAVE_FILE, "rb") as f:
                    return pickle.load(f)
            except Exception:
                pass
        return None

# ─────────────────────────────────────────────
# SETTINGS MENU
# ─────────────────────────────────────────────

def settings_menu():
    settings = load_settings()
    while True:
        console.clear()
        console.print(Rule("[bold cyan]⚙  Settings[/bold cyan]"))
        opts = [
            ("1", "Number of AI opponents", "num_ai"),
            ("2", "Starting chips", "starting_chips"),
            ("3", "Small blind", "small_blind"),
            ("4", "Big blind", "big_blind"),
            ("5", "Max rebuys (0 = tournament)", "max_rebuys"),
            ("6", "Blind increase every N hands (0=off)", "blind_increase_hands"),
            ("7", "Blind increase %", "blind_increase_pct"),
            ("8", "AI think delay (seconds)", "ai_think_delay"),
            ("9", "Show win odds", "show_win_odds"),
            ("A", "Show action log", "show_action_log"),
            ("B", "Show ASCII card art", "show_ascii_cards"),
        ]
        for key, label, skey in opts:
            val = settings[skey]
            console.print(f"  [{key}] {label}: [bold cyan]{val}[/bold cyan]")
        console.print("\n  [S] Save & Return   [X] Cancel")
        choice = Prompt.ask("Choose").strip().upper()
        if choice == "S":
            save_settings(settings)
            console.print("[green]Saved![/green]")
            time.sleep(0.7)
            return settings
        elif choice == "X":
            return settings
        else:
            mapping = {k: (label, skey) for k, label, skey in opts}
            if choice in mapping:
                label, skey = mapping[choice]
                cur = settings[skey]
                if isinstance(cur, bool):
                    settings[skey] = not cur
                else:
                    try:
                        new_val = Prompt.ask(f"{label}", default=str(cur))
                        settings[skey] = type(cur)(new_val)
                    except ValueError:
                        pass

# ─────────────────────────────────────────────
# MAIN MENU
# ─────────────────────────────────────────────

def splash():
    console.clear()
    art = """
[bold red]  ♠ ♥ ♦ ♣[/bold red]
[bold white]  ████████╗███████╗██████╗ ███╗   ███╗██╗███╗   ██╗ █████╗ ██╗
  ╚══██╔══╝██╔════╝██╔══██╗████╗ ████║██║████╗  ██║██╔══██╗██║
     ██║   █████╗  ██████╔╝██╔████╔██║██║██╔██╗ ██║███████║██║
     ██║   ██╔══╝  ██╔══██╗██║╚██╔╝██║██║██║╚██╗██║██╔══██║██║
     ██║   ███████╗██║  ██║██║ ╚═╝ ██║██║██║ ╚████║██║  ██║███████╗
     ╚═╝   ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝╚═╝  ╚═══╝╚═╝  ╚═╝╚══════╝[/bold white]
[bold red]  ♠ ♥  TEXAS HOLD'EM  ♦ ♣[/bold red]
"""
    console.print(Panel(art, border_style="yellow", padding=(0, 4)))

def main_menu():
    while True:
        splash()
        console.print()
        console.print("  [bold green][N][/bold green] New Game")
        console.print("  [bold yellow][L][/bold yellow] Load Saved Game")
        console.print("  [bold cyan][H][/bold cyan] Hand History")
        console.print("  [bold magenta][S][/bold magenta] Statistics")
        console.print("  [bold white][O][/bold white] Options / Settings")
        console.print("  [bold red][Q][/bold red] Quit")
        console.print()
        choice = Prompt.ask("Choose").strip().upper()

        if choice == "Q":
            console.print("\n[bold]Thanks for playing! 🃏[/bold]\n")
            sys.exit(0)

        elif choice == "N":
            settings = load_settings()
            game = PokerGame(settings)
            run_game(game)

        elif choice == "L":
            game = PokerGame.load_game()
            if game:
                console.print("[green]Game loaded![/green]")
                time.sleep(0.7)
                run_game(game)
            else:
                console.print("[red]No saved game found.[/red]")
                time.sleep(1)

        elif choice == "H":
            show_history()

        elif choice == "S":
            game = PokerGame.load_game()
            if game:
                game.show_stats()
            else:
                console.print("[red]No game data found. Start a game first.[/red]")
                time.sleep(1)

        elif choice == "O":
            settings_menu()

def run_game(game: PokerGame):
    while True:
        alive = [p for p in game.players if p.chips > 0]
        if len(alive) < 2:
            break

        result = game.play_hand()
        if not result:
            human = next((p for p in game.players if p.is_human), None)
            if human and human.chips <= 0:
                console.print(Panel("[bold red]💸 You're out of chips! Game over.[/bold red]", border_style="red"))
            else:
                console.print(Panel("[bold green]🏆 You're the last one standing! You win the tournament![/bold green]", border_style="yellow"))
            game.show_stats()
            break

        # Between hands menu
        console.print("\n  [bold green][Enter][/bold green] Next Hand   [bold cyan][V][/bold cyan] Stats   [bold yellow][S][/bold yellow] Save   [bold red][Q][/bold red] Quit to Menu")
        choice = Prompt.ask("", default="").strip().upper()
        if choice == "V":
            game.show_stats()
        elif choice == "S":
            game.save_game()
        elif choice == "Q":
            if Confirm.ask("Save before quitting?"):
                game.save_game()
            break

def show_history():
    if not HISTORY_FILE.exists():
        console.print("[red]No hand history found.[/red]")
        time.sleep(1)
        return
    with open(HISTORY_FILE) as f:
        records = json.load(f)
    console.clear()
    console.print(Rule("[bold cyan]📜 Hand History[/bold cyan]"))
    table = Table(box=box.SIMPLE, header_style="bold magenta")
    table.add_column("#", width=5)
    table.add_column("Winner", width=12)
    table.add_column("Pot", justify="right", width=10)
    table.add_column("Winning Hand", width=18)
    table.add_column("Board", width=20)
    table.add_column("Time", width=20)
    for r in records[-30:]:
        table.add_row(
            str(r["hand"]),
            r["winner"],
            f"{r['pot']:,}",
            r["winning_hand"],
            " ".join(r["community"]),
            r["time"][:16],
        )
    console.print(table)
    Prompt.ask("\n[dim]Press Enter to return[/dim]")

# ─────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    main_menu()