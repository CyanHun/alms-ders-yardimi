"""almscore: ALMS (Perculus) ders izleme cekirdegi.

VDS paneli ve masaustu uygulamasi ayni cekirdegi kullanir:
- client:  ALMS girisi ve API istekleri
- lessons: tamamlanma kurallari ve ders evresi (saf fonksiyonlar)
- engine:  bolme motoru (doldurma, sira, takilma, canli ders, senkron)
- storage: hesap, ayar ve onbellek dosyalari
Tarayiciyi yoneten kisim (Player) cekirdegin disindadir; engine.Player arayuzunu uygular.
"""

__version__ = "1.1.0"

from .client import AlmsClient, AlmsError, SchoolConfig, KUN  # noqa: F401
from .engine import Engine, Player  # noqa: F401
from .storage import Storage  # noqa: F401
