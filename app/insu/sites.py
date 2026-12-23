"""대상 사이트."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Site:
    key: str
    name: str
    url: str
    host: str
    doc: str
    guide: str


SITES = [
    Site("nps", "국민연금", "https://edi.nps.or.kr/", "nps.or.kr", "국민연금 고지내역",
         "[사업장전환]에서 관리번호로 거래처 찾아 선택 → [국민연금보험료 결정내역] → 이 고지월의 줄 → [엑셀저장] 또는 [통합저장]"),
    Site("nhis", "건강보험", "https://edi.nhis.or.kr/homeapp/wep/m/retrieveMain.xx", "nhis.or.kr", "건강보험 고지내역",
         "업무대행 사업장 선택에서 거래처 찾아 선택 → [보험료 고지내역서] → 이 고지월 → 엑셀 저장 또는 출력"),
    Site("comwel", "고용·산재", "https://total.comwel.or.kr/", "comwel.or.kr", "고용산재보험 고지내역",
         "보험료 조회 화면에서 거래처 관리번호와 고지월을 넣고 조회 → 엑셀 저장 또는 출력"),
]
BY_KEY = {s.key: s for s in SITES}
