from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Final

from api.database import Game

if TYPE_CHECKING:
    from collections.abc import Mapping


class CodeSource(StrEnum):
    GAMESRADAR = "gamesradar"
    POCKETTACTICS = "pockettactics"
    PRYDWEN = "prydwen"
    GAMERANT = "gamerant"
    TRYHARD_GUIDES = "tryhardguides"
    HSR_FANDOM = "hsr_fandom"
    GI_FANDOM = "gi_fandom"
    ZZZ_FANDOM = "zzz_fandom"
    HOYOLAB = "hoyolab"
    PCGAMER = "pcgamer"
    GAME8 = "game8"


CODE_URLS: Final[Mapping[Game, dict[CodeSource, str]]] = {
    Game.genshin: {
        CodeSource.GAMESRADAR: "https://www.gamesradar.com/genshin-impact-codes-redeem/",
        CodeSource.POCKETTACTICS: "https://www.pockettactics.com/genshin-impact/codes",
        CodeSource.GI_FANDOM: "https://genshin-impact.fandom.com/api.php?action=query&prop=revisions&titles=Promotional_Code&rvprop=content&rvslots=main&format=json",
        CodeSource.HOYOLAB: "https://bbs-api-os.hoyolab.com/community/painter/wapi/circle/channel/guide/material?game_id=2",
    },
    Game.hkrpg: {
        CodeSource.GAMESRADAR: "https://www.gamesradar.com/honkai-star-rail-codes-redeem/",
        CodeSource.POCKETTACTICS: "https://www.pockettactics.com/honkai-star-rail/codes",
        CodeSource.PRYDWEN: "https://www.prydwen.gg/star-rail/",
        CodeSource.HSR_FANDOM: "https://honkai-star-rail.fandom.com/api.php?action=query&prop=revisions&titles=Redemption_Code&rvprop=content&rvslots=main&format=json",
        CodeSource.HOYOLAB: "https://bbs-api-os.hoyolab.com/community/painter/wapi/circle/channel/guide/material?game_id=6",
    },
    Game.nap: {
        CodeSource.GAMESRADAR: "https://www.gamesradar.com/games/action-rpg/zenless-zone-zero-codes/",
        CodeSource.POCKETTACTICS: "https://www.pockettactics.com/zenless-zone-zero/codes",
        CodeSource.ZZZ_FANDOM: "https://zenless-zone-zero.fandom.com/api.php?action=query&prop=revisions&titles=Redemption_Code&rvprop=content&rvslots=main&format=json",
        CodeSource.HOYOLAB: "https://bbs-api-os.hoyolab.com/community/painter/wapi/circle/channel/guide/material?game_id=8",
    },
    Game.hyg: {
        CodeSource.PCGAMER: "https://www.pcgamer.com/games/life-sim/petit-planet-codes/",
        CodeSource.GAME8: "https://game8.co/games/Petit-Planet/archives/636577",
        CodeSource.HOYOLAB: "https://bbs-api-os.hoyolab.com/community/painter/wapi/circle/channel/guide/material?game_id=10",
    },
}
