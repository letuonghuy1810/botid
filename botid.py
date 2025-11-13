import os
import sys
import time
import json
import threading
import subprocess
import random
import string
from datetime import datetime

# ==== AUTO INSTALL REQUESTS ====
try:
    import requests
except Exception:
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--user", "requests"])
    os.execv(sys.executable, [sys.executable] + sys.argv)


# ============================================================
# 🔧 CONFIG
# ============================================================
BOT_A_TOKEN = "8327887279:AAFXOI5iOsYtFDTAWTBV93W91dXVMmNIsM8"         # Bot chính (anti spam, link ảnh, id)
BOT_B_TOKEN = "8519603813:AAF97Oy7NoN6_w3wsAd-PUf6tYw9YUeOFtg"         # Bot quản lý / thống kê
ADMIN_ID = "7059122227"                # ID admin (số)
BOT_B_CHATID = "7059122227"            # chat_id Bot A gửi báo cáo / spam-ban sang Bot B

ADMIN_CONTACT_LINK = "https://t.me/lthuyyy1810"

API_A = f"https://api.telegram.org/bot{BOT_A_TOKEN}/"
API_B = f"https://api.telegram.org/bot{BOT_B_TOKEN}/"
FILE_URL = f"https://api.telegram.org/file/bot{BOT_A_TOKEN}/"


# ============================================================
# 🔥 BIẾN DÙNG CHUNG GIỮA 2 BOT
# ============================================================
START_TIME = time.time()

# thống kê trong ngày (Bot A cập nhật, Bot B đọc)
daily_stats = {
    "photo_to_link": 0,
    "get_id": 0,
    "unique_users": set(),
    "banned_count": 0
}

# danh sách user bị ban vì spam (Bot A cập nhật, Bot B đọc)
# uid -> {"key":..., "name":..., "username":..., "time":...}
banned_users = {}

stats_lock = threading.Lock()
ban_lock = threading.Lock()


# ============================================================
# 🔥 BOT A - BOT CHÍNH (ANTI SPAM + KEY)
# ============================================================
OFFSET_A = 0

spam_track = {}         # uid -> [timestamps]
SPAM_LIMIT = 5
SPAM_WINDOW = 20  # giây


def sendA(chat_id, text, reply_markup=None, parse_mode=None):
    data = {"chat_id": chat_id, "text": text}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    if parse_mode:
        data["parse_mode"] = parse_mode
    try:
        requests.post(API_A + "sendMessage", data=data, timeout=10)
    except Exception as e:
        print("[BotA][send] ERR:", e)


def sendToB(text, parse_mode="Markdown"):
    data = {"chat_id": BOT_B_CHATID, "text": text, "parse_mode": parse_mode}
    try:
        requests.post(API_B + "sendMessage", data=data, timeout=10)
    except Exception as e:
        print("[BotA->BotB] ERR:", e)


def menuA():
    return {
        "keyboard": [
            [{"text": "🆔 Lấy ID"}, {"text": "⏱ Uptime"}],
            [{"text": "📞 Admin"}, {"text": "🧾 Thông tin Tool"}]
        ],
        "resize_keyboard": True
    }


def uptime_text():
    s = int(time.time() - START_TIME)
    d = s // 86400
    h = (s % 86400) // 3600
    m = (s % 3600) // 60
    sec = s % 60
    out = ""
    if d: out += f"{d} ngày "
    if h: out += f"{h} giờ "
    if m: out += f"{m} phút "
    out += f"{sec} giây"
    return out


def gen_key(length=8):
    chars = string.ascii_uppercase + string.digits
    return "".join(random.choice(chars) for _ in range(length))


def get_link(file_id):
    try:
        r = requests.get(API_A + "getFile", params={"file_id": file_id}, timeout=10)
        j = r.json()
        if j.get("ok"):
            return FILE_URL + j["result"]["file_path"]
    except Exception as e:
        print("[BotA][get_link] ERR:", e)
    return None


def lock_message(chat_id):
    msg = (
        "🚫 *Bạn đã bị khóa vì spam bot quá nhiều trong thời gian ngắn.*\n\n"
        "Để mở khóa, hãy liên hệ admin để lấy *KEY kích hoạt*:\n"
        f"👉 {ADMIN_CONTACT_LINK}\n\n"
        "Sau khi có key, hãy gửi lệnh:\n"
        "`/unlock KEY_CỦA_BẠN`\n"
    )
    sendA(chat_id, msg, parse_mode="Markdown", reply_markup=None)


def ban_user(uid, name, username, chat_id):
    """Bot A ban vì spam, tạo key, gửi thông báo cho Bot B và báo cho user."""
    key = gen_key()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with ban_lock:
        banned_users[uid] = {
            "key": key,
            "name": name or "Không rõ",
            "username": username or "",
            "time": now
        }

    with stats_lock:
        daily_stats["banned_count"] += 1

    # gửi cho Bot B để admin xem
    text = (
        "⛔ *SPAM BAN TỪ BOT A*\n"
        f"👤 User: *{name or 'Không rõ'}*\n"
        f"🆔 ID: `{uid}`\n"
        f"🔗 Username: @{(username or 'không_có')}\n"
        f"🔑 Key kích hoạt: `{key}`\n"
        f"🕒 Thời gian: {now}\n"
    )
    sendToB(text, parse_mode="Markdown")

    # gửi ngay cho user bị khóa
    lock_message(chat_id)


def check_spam_and_ban(uid, name, username, chat_id):
    """
    Kiểm tra spam trong 20s, nếu >=5 tin thì ban.
    Trả về True nếu đã bị ban / đang bị ban.
    """
    now = time.time()

    with ban_lock:
        if uid in banned_users:
            # Đã bị khóa rồi → chỉ nhắc lại
            lock_message(chat_id)
            return True

    if uid not in spam_track:
        spam_track[uid] = []

    # chỉ giữ tin trong 20s gần nhất
    spam_track[uid] = [t for t in spam_track[uid] if now - t <= SPAM_WINDOW]
    spam_track[uid].append(now)

    if len(spam_track[uid]) >= SPAM_LIMIT:
        # ✅ Ban ngay LẦN GỬI TIÊN NHẮN THỨ 5
        ban_user(uid, name, username, chat_id)
        return True

    return False


def handle_message_A(msg):
    chat_id = msg["chat"]["id"]
    uid = msg["from"]["id"]
    name = msg["from"].get("first_name", "")
    username = msg["from"].get("username", "")
    text = (msg.get("text", "") or "").strip()

    # thống kê user
    with stats_lock:
        daily_stats["unique_users"].add(uid)

    # ===== 1. /unlock xử lý TRƯỚC (kể cả đang bị ban) =====
    if text.startswith("/unlock"):
        parts = text.split(maxsplit=1)
        if len(parts) != 2:
            sendA(chat_id, "🔑 Dùng: `/unlock KEY_CỦA_BẠN`", parse_mode="Markdown")
            return

        key = parts[1].strip().upper()

        with ban_lock:
            info = banned_users.get(uid)

            if not info:
                sendA(chat_id, "✅ Bạn không bị khóa, có thể dùng bot bình thường.", reply_markup=menuA())
                return

            if info["key"].upper() == key:
                # mở khóa
                del banned_users[uid]
                spam_track.pop(uid, None)
                sendA(
                    chat_id,
                    "✅ *Mở khóa thành công!*\nBạn đã có thể dùng lại đầy đủ chức năng bot.",
                    reply_markup=menuA(),
                    parse_mode="Markdown"
                )
            else:
                sendA(chat_id, "❌ KEY không đúng. Vui lòng liên hệ admin.")
        return

    # ===== 2. Đang bị ban → chỉ hiển thị hướng dẫn =====
    with ban_lock:
        if uid in banned_users:
            lock_message(chat_id)
            return

    # ===== 3. Check spam (trừ admin). Nếu spam → ban + gửi KEY + THÔNG BÁO NGAY =====
    if uid != ADMIN_ID:
        if check_spam_and_ban(uid, name, username, chat_id):
            # ✅ đảm bảo nếu vì lý do gì đó lock_message chưa gửi, vẫn gửi lại
            with ban_lock:
                if uid in banned_users:
                    lock_message(chat_id)
            return

    # ===== 4. Chức năng bình thường =====

    # ẢNH → LINK
    if "photo" in msg:
        photos = msg["photo"]
        largest = photos[-1]
        file_id = largest["file_id"]
        link = get_link(file_id)
        if link:
            with stats_lock:
                daily_stats["photo_to_link"] += 1
            sendA(chat_id, f"📷 Link ảnh của bạn:\n{link}")
        else:
            sendA(chat_id, "⚠ Không lấy được link ảnh.")
        return

    # Bot A không xử lý /thongke, /banlist
    if text in ("/thongke", "/banlist"):
        sendA(chat_id, "❌ Lệnh này chỉ dùng trên BOT B.", reply_markup=menuA())
        return

    if text == "/start":
        sendA(chat_id, f"👋 Xin chào *{name}*!", reply_markup=menuA(), parse_mode="Markdown")
        return

    if text in ("/iduser", "🆔 Lấy ID"):
        with stats_lock:
            daily_stats["get_id"] += 1
        msg_ = f"🆔 ID của bạn: `{uid}`"
        if username:
            msg_ += f"\n🔹 Username: @{username}"
        sendA(chat_id, msg_, parse_mode="Markdown")
        return

    if text in ("/uptime", "⏱ Uptime"):
        sendA(chat_id, f"⏳ Bot đã chạy: *{uptime_text()}*", parse_mode="Markdown")
        return

    if text == "📞 Admin":
        info = (
            "📞 *Liên hệ Admin để lấy KEY mở khóa hoặc hỗ trợ:*\n"
            f"{ADMIN_CONTACT_LINK}"
        )
        sendA(chat_id, info, parse_mode="Markdown")
        return

    if text == "🧾 Thông tin Tool":
        info = (
            "🧾 *LTH - TOOL TO ĐI (BOT A)*\n\n"
            "✔ Lấy ID\n"
            "✔ Chuyển ảnh → link\n"
            "✔ Chống spam: 5 tin / 20s → khóa\n"
            "✔ Mở khóa bằng KEY do admin cấp\n"
        )
        sendA(chat_id, info, parse_mode="Markdown", reply_markup=menuA())
        return

    sendA(chat_id, "❓ Không hiểu… hãy chọn trong menu nhé.", reply_markup=menuA())


def botA_loop():
    global OFFSET_A
    print("✅ Bot A đang chạy...")
    while True:
        try:
            r = requests.get(
                API_A + "getUpdates",
                params={"offset": OFFSET_A, "timeout": 30},
                timeout=35
            )
            j = r.json()
            if not j.get("ok"):
                continue
            for upd in j.get("result", []):
                OFFSET_A = upd["update_id"] + 1
                if "message" in upd:
                    handle_message_A(upd["message"])
        except Exception as e:
            print("[BotA] ERR:", e)
            time.sleep(2)


# ============================================================
# 🔥 BOT B - QUẢN LÝ / THỐNG KÊ
# ============================================================
OFFSET_B = 0
last_report_day_B = ""  # auto gửi cho admin 23h mỗi ngày


def sendB(chat_id, text, reply_markup=None, parse_mode=None):
    data = {"chat_id": chat_id, "text": text}
    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup)
    if parse_mode:
        data["parse_mode"] = parse_mode
    try:
        requests.post(API_B + "sendMessage", data=data, timeout=10)
    except Exception as e:
        print("[BotB][send] ERR:", e)


def menuB():
    return {
        "keyboard": [
            [{"text": "📊 Thống kê hôm nay"}, {"text": "⛔ Danh sách ban"}],
            [{"text": "ℹ Hướng dẫn"}]
        ],
        "resize_keyboard": True
    }


def format_report_snapshot():
    with stats_lock:
        photo = daily_stats["photo_to_link"]
        get_id = daily_stats["get_id"]
        unique = len(daily_stats["unique_users"])
        banned = daily_stats["banned_count"]

    today = datetime.now().strftime("%Y-%m-%d")
    now_t = datetime.now().strftime("%H:%M:%S")

    return (
        "📊 *THỐNG KÊ HIỆN TẠI TỪ BOT A*\n"
        "────────────────────────\n"
        f"📸 Ảnh chuyển link: *{photo}*\n"
        f"🆔 Lấy ID: *{get_id}*\n"
        f"👥 User dùng bot: *{unique}*\n"
        f"⛔ User bị khóa spam: *{banned}*\n"
        "────────────────────────\n"
        f"📅 Ngày: *{today}*\n"
        f"🕒 Lúc: *{now_t}*\n"
        "────────────────────────\n"
        "🔥 *BOT B – LTH TOOL* 🔥"
    )


def format_banlist_snapshot():
    with ban_lock:
        if not banned_users:
            return "✅ Hiện chưa có ai bị khóa vì spam (hoặc danh sách trống)."

        lines = ["⛔ *DANH SÁCH USER BỊ KHÓA SPAM*", "────────────────────────"]
        for i, (uid, info) in enumerate(banned_users.items(), start=1):
            lines.append(
                f"{i}) 👤 *{info['name']}*\n"
                f"   🆔 ID: `{uid}`\n"
                f"   🔗 Username: @{info['username'] or 'không_có'}\n"
                f"   🔑 Key: `{info['key']}`\n"
                f"   🕒 Thời gian: {info['time']}"
            )
        lines.append("────────────────────────")
        lines.append("🔥 *Dùng KEY để hướng dẫn user /unlock bên BOT A*")
        return "\n".join(lines)


def auto_daily_report_B():
    """Bot B tự gửi thống kê mỗi ngày 23:00 cho ADMIN_ID."""
    global last_report_day_B
    now = datetime.now()
    today = now.strftime("%Y-%m-%d")
    if now.hour == 23 and last_report_day_B != today:
        text = format_report_snapshot()
        sendB(ADMIN_ID, text, parse_mode="Markdown")
        last_report_day_B = today
        # reset thống kê cho ngày mới
        with stats_lock:
            daily_stats["photo_to_link"] = 0
            daily_stats["get_id"] = 0
            daily_stats["unique_users"] = set()
            daily_stats["banned_count"] = 0


def handle_message_B(msg):
    chat_id = msg["chat"]["id"]
    uid = msg["from"]["id"]
    text = (msg.get("text", "") or "").strip()

    is_admin = str(uid) == str(ADMIN_ID)

    # Tin nhắn spam-ban do Bot A gửi → chỉ để admin đọc, không cần trả lời
    if text.startswith("⛔ *SPAM BAN TỪ BOT A"):
        return

    if text == "/start":
        sendB(chat_id, "👋 Đây là *BOT B* (quản lý & thống kê Bot A).", reply_markup=menuB(), parse_mode="Markdown")
        return

    if text == "/menu":
        sendB(chat_id, "📋 Menu BOT B:", reply_markup=menuB())
        return

    # /thongke hoặc nút thống kê → xem realtime bất cứ lúc nào
    if text in ("📊 Thống kê hôm nay", "/thongke"):
        if not is_admin:
            sendB(chat_id, "❌ Lệnh này chỉ dành cho admin.", reply_markup=menuB())
            return
        sendB(chat_id, format_report_snapshot(), parse_mode="Markdown")
        return

    # /banlist → đọc trực tiếp banned_users
    if text in ("⛔ Danh sách ban", "/banlist"):
        if not is_admin:
            sendB(chat_id, "❌ Lệnh này chỉ dành cho admin.", reply_markup=menuB())
            return
        sendB(chat_id, format_banlist_snapshot(), parse_mode="Markdown")
        return

    if text == "ℹ Hướng dẫn":
        guide = (
            "ℹ *Hướng dẫn BOT B:*\n\n"
            "• Xem thống kê realtime của BOT A.\n"
            "• Mỗi 23:00 tự gửi thống kê ngày cho admin.\n"
            "• Xem danh sách user bị khóa spam.\n\n"
            "• Lệnh:\n"
            "   • /thongke hoặc nút 📊: xem thống kê ngày (admin)\n"
            "   • /banlist hoặc nút ⛔: xem danh sách user bị khóa spam (admin)\n"
            "   • /menu: hiện lại menu\n"
        )
        sendB(chat_id, guide, reply_markup=menuB(), parse_mode="Markdown")
        return

    sendB(chat_id, "❓ Không hiểu… hãy dùng menu.", reply_markup=menuB())


def botB_loop():
    global OFFSET_B
    print("✅ Bot B đang chạy...")
    while True:
        auto_daily_report_B()
        try:
            r = requests.get(
                API_B + "getUpdates",
                params={"offset": OFFSET_B, "timeout": 30},
                timeout=35
            )
            j = r.json()
            if not j.get("ok"):
                continue
            for upd in j.get("result", []):
                OFFSET_B = upd["update_id"] + 1
                if "message" in upd:
                    handle_message_B(upd["message"])
        except Exception as e:
            print("[BotB] ERR:", e)
            time.sleep(2)


# ============================================================
# 🔥 CHẠY CẢ HAI BOT CÙNG LÚC
# ============================================================
if __name__ == "__main__":
    print("🔥 Đang khởi động BOT A & BOT B...")
    tA = threading.Thread(target=botA_loop, daemon=True)
    tB = threading.Thread(target=botB_loop, daemon=True)
    tA.start()
    tB.start()

    while True:
        time.sleep(10)