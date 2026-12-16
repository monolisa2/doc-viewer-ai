class UserFacingError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류(문서 상태의 error 칼럼에 저장)."""
