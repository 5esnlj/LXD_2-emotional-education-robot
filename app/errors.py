ERRORS = {
    "SESSION_GONE": (404, "다시 시작해 줘."),
    "STALE": (409, "화면을 다시 확인해 줘."),
    "REUSED_ID": (409, "이미 사용한 요청 번호야."),
    "INVALID_BODY": (422, "입력한 내용을 확인해 줘."),
    "INVALID_EVENT": (422, "지금 화면의 보기에서 골라 줘."),
    "BUSY": (503, "아직 생각하고 있어. 잠시만 기다려 줘."),
    "STORE_UNAVAILABLE": (503, "저장소를 확인한 뒤 다시 시작해 줘."),
}


class Problem(Exception):
    def __init__(self, code: str):
        self.code = code
        self.status, self.message = ERRORS[code]
        super().__init__(code)
