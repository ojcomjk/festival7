"""학교축제 외부 방문자 사전등록 앱 (Streamlit + 구글시트 + Apps Script)"""

import io
import re
from pathlib import Path

import qrcode
import requests
import streamlit as st
import streamlit.components.v1 as components

# ── 학교에 맞게 바꿔 쓰는 부분 ─────────────────────────────
APP_TITLE = "학교축제 방문자 사전등록"
PRIVACY_NOTICE = """
- **수집 항목**: 학교, 학번(선택), 이름, 연락처, 방문 목적
- **이용 목적**: 축제 외부 방문자 확인 및 출입 안내
- **보유 기간**: 축제 종료 후 30일 이내 파기
- 동의하지 않을 수 있으나, 이 경우 사전등록을 할 수 없습니다.
- 만 14세 미만은 보호자가 동의하고 등록해 주세요.
"""
# ──────────────────────────────────────────────────────

# 이 목록을 바꾸면 apps_script/Code.gs의 PURPOSES도 똑같이 바꿔야 합니다.
PURPOSES = ["축제 관람", "학생·교직원 가족", "학교 관계자", "초청 및 업무", "공연", "기타"]

ERRORS = {
    "PHONE_USED": "이미 다른 이름으로 등록된 연락처입니다. 이름과 연락처를 확인해 주세요.",
    "STUDENT_USED": "이미 등록된 학번입니다. 등록할 때 쓴 연락처로 ‘내 QR코드 찾기’를 이용해 주세요.",
    "NOT_FOUND": "일치하는 등록 정보가 없습니다. 이름과 연락처를 확인해 주세요.",
    "INVALID": "입력한 내용을 다시 확인해 주세요.",
    "BUSY": "지금 등록이 몰리고 있습니다. 잠시 후 다시 눌러 주세요.",
    "UNAUTHORIZED": "앱 설정 오류입니다. 관리자에게 알려 주세요. (API_KEY 불일치)",
    "NETWORK": "구글시트에 연결하지 못했습니다. 잠시 후 다시 시도해 주세요.",
}

device_store = components.declare_component(
    "device_store", path=str(Path(__file__).parent / "device_store")
)


class ApiError(Exception):
    def __init__(self, code: str):
        super().__init__(ERRORS.get(code, "일시적인 오류입니다. 잠시 후 다시 시도해 주세요."))
        self.code = code


def call_sheet(action: str, **data) -> dict:
    """Apps Script 웹 앱을 호출해 구글시트에 저장하거나 조회한다."""
    try:
        response = requests.post(
            st.secrets["APPS_SCRIPT_URL"],
            json={"key": st.secrets["API_KEY"], "action": action, "data": data},
            timeout=40,
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        raise ApiError("NETWORK") from None
    if not result.get("ok"):
        raise ApiError(result.get("error", ""))
    return result


def normalize_phone(text: str) -> str | None:
    digits = re.sub(r"\D", "", text)
    if digits.startswith("82"):
        digits = "0" + digits[2:].lstrip("0")
    return digits if re.fullmatch(r"01[016789]\d{7,8}", digits) else None


@st.cache_data(show_spinner=False, max_entries=500)
def make_qr_png(text: str) -> bytes:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=12, border=4)
    qr.add_data(text.encode("utf-8"))
    qr.make(fit=True)
    buffer = io.BytesIO()
    qr.make_image(fill_color="black", back_color="white").save(buffer, format="PNG")
    return buffer.getvalue()


def qr_text(v: dict) -> str:
    """QR코드에 담는 내용. 화면을 찍히면 누구나 읽을 수 있어 연락처는 넣지 않는다."""
    return "\n".join(
        [
            "[학교축제 방문자]",
            f"등록번호: {v['id']}",
            f"학교: {v['school']}",
            f"학번: {v['studentId'] or '-'}",
            f"이름: {v['name']}",
            f"방문목적: {v['purpose']}",
        ]
    )


def keep(visitor: dict) -> None:
    """QR코드를 화면에 띄우고 이 기기에 보관한다."""
    st.session_state.visitor = visitor
    st.session_state.store = ("save", visitor["id"])


def forget() -> None:
    st.session_state.visitor = None
    st.session_state.notice = None
    st.session_state.store = ("clear", "")


def show_pass(v: dict, can_store: bool) -> None:
    if st.session_state.notice:
        st.success(st.session_state.notice)

    png = make_qr_png(qr_text(v))
    with st.container(border=True):
        st.markdown("#### 나의 방문 QR코드")
        _, middle, _ = st.columns([1, 4, 1])
        middle.image(png, width="stretch")
        # st.text: 입력값이 마크다운으로 해석되지 않도록 글자 그대로 표시
        st.text(
            f"이름: {v['name']}\n"
            f"학교: {v['school']}\n"
            f"학번: {v['studentId'] or '-'}\n"
            f"연락처: {v['phone']}\n"
            f"방문 목적: {v['purpose']}\n"
            f"등록 상태: {v['status']} ({v['createdAt']})\n"
            f"등록번호: {v['id']}"
        )

    safe_name = re.sub(r"[^\w가-힣-]", "", v["name"]) or "방문자"
    st.download_button(
        "QR코드 이미지로 저장",
        data=png,
        file_name=f"축제방문QR_{safe_name}.png",
        mime="image/png",
        type="primary",
        width="stretch",
        on_click="ignore",
    )
    st.caption("저장 버튼이 안 되면 QR코드를 길게 눌러 저장하거나 화면을 캡처하세요.")
    if can_store:
        st.info("이 QR코드는 이 기기에 보관됩니다. 같은 브라우저로 다시 열면 바로 나타납니다.")
    else:
        st.warning("이 브라우저에서는 보관 기능을 쓸 수 없습니다. 이미지로 꼭 저장해 주세요.")
    st.button("이 기기에서 QR코드 지우기", on_click=forget, width="stretch")
    st.caption("공용 기기라면 꼭 지워 주세요. 등록은 유지되며 ‘내 QR코드 찾기’로 다시 볼 수 있습니다.")


def register_form() -> None:
    with st.form("register"):
        school = st.text_input("학교 *", max_chars=50, placeholder="예: 한빛고등학교")
        student_id = st.text_input("학번", max_chars=20, placeholder="학생이 아니면 비워 두세요")
        name = st.text_input("이름 *", max_chars=30)
        phone = st.text_input("연락처 *", max_chars=20, placeholder="010-1234-5678")
        purpose = st.selectbox(
            "방문 목적 *", PURPOSES, index=None, placeholder="선택하세요", filter_mode=None
        )
        with st.expander("개인정보 수집·이용 안내", expanded=True):
            st.markdown(PRIVACY_NOTICE)
        agreed = st.checkbox("개인정보 수집·이용에 동의합니다. *")
        submitted = st.form_submit_button("등록완료", type="primary", width="stretch")

    if not submitted:
        return
    phone_digits = normalize_phone(phone)
    problems = []
    if not school.strip():
        problems.append("학교를 입력해 주세요.")
    if not name.strip():
        problems.append("이름을 입력해 주세요.")
    if not phone_digits:
        problems.append("휴대전화 번호를 정확히 입력해 주세요. 예: 010-1234-5678")
    if not purpose:
        problems.append("방문 목적을 선택해 주세요.")
    if not agreed:
        problems.append("개인정보 수집·이용에 동의해 주세요.")
    if problems:
        st.error("  \n".join(problems))
        return

    try:
        with st.spinner("등록하고 있습니다…"):
            result = call_sheet(
                "register",
                school=school,
                studentId=student_id,
                name=name,
                phone=phone_digits,
                purpose=purpose,
            )
    except ApiError as error:
        st.error(str(error))
        return
    keep(result["visitor"])
    st.session_state.notice = (
        "이미 등록하셨습니다. QR코드는 한 사람당 하나라서 기존 QR코드를 보여 드립니다."
        if result["duplicate"]
        else "등록이 완료되었습니다. 방문할 때 이 QR코드를 보여 주세요."
    )
    st.rerun()


def find_form() -> None:
    with st.form("find"):
        name = st.text_input("이름", max_chars=30)
        phone = st.text_input("연락처", max_chars=20, placeholder="010-1234-5678")
        submitted = st.form_submit_button("내 QR코드 찾기", type="primary", width="stretch")
    if not submitted:
        return
    phone_digits = normalize_phone(phone)
    if not name.strip() or not phone_digits:
        st.error("등록할 때 입력한 이름과 연락처를 입력해 주세요.")
        return
    try:
        with st.spinner("찾고 있습니다…"):
            result = call_sheet("find", name=name, phone=phone_digits)
    except ApiError as error:
        st.error(str(error))
        return
    keep(result["visitor"])
    st.session_state.notice = None
    st.rerun()


def main() -> None:
    st.set_page_config(page_title=APP_TITLE, page_icon="🎪", layout="centered")
    st.markdown(f"## {APP_TITLE}")

    try:
        ready = bool(st.secrets["APPS_SCRIPT_URL"] and st.secrets["API_KEY"])
    except (KeyError, FileNotFoundError):
        ready = False
    if not ready:
        st.warning("아직 구글시트와 연결되지 않았습니다. README.md의 3단계(Secrets 설정)를 진행해 주세요.")
        st.stop()

    st.session_state.setdefault("visitor", None)
    st.session_state.setdefault("notice", None)
    st.session_state.setdefault("store", ("read", ""))

    # 화면(QR 또는 입력 양식)이 바뀌어도 컴포넌트가 유지되도록 항상 같은 자리에서 실행
    action, visitor_id = st.session_state.store
    stored = device_store(action=action, visitor_id=visitor_id, key="device_store", default=None)

    # 이 기기에 보관된 등록번호가 있으면 QR코드를 자동으로 불러온다
    if st.session_state.visitor is None and action == "read" and stored and stored["id"]:
        try:
            with st.spinner("보관된 QR코드를 불러오고 있습니다…"):
                st.session_state.visitor = call_sheet("get", id=stored["id"])["visitor"]
        except ApiError as error:
            if error.code == "NOT_FOUND":  # 관리자가 시트에서 삭제한 등록
                forget()
                st.rerun()
            st.error(str(error))
            st.button("보관된 QR코드 다시 불러오기")

    if st.session_state.visitor:
        show_pass(st.session_state.visitor, can_store=not stored or stored["available"])
        return

    st.write("외부 방문자는 방문 전에 등록해 주세요. QR코드는 한 사람당 하나만 발급됩니다.")
    register_tab, find_tab = st.tabs(["사전등록", "내 QR코드 찾기"])
    with register_tab:
        register_form()
    with find_tab:
        find_form()


main()
