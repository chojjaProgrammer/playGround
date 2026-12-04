# 1. Flask 및 MySQL 설정
import os

from flask import Flask, jsonify, request
import pymysql

app = Flask(__name__)


# 2. MySQL 연결
def get_connection():
    db_user = os.environ.get("CARROT_DB_USER")
    db_password = os.environ.get("CARROT_DB_PASSWORD")
    if not db_user or db_password is None:
        raise pymysql.MySQLError("Set CARROT_DB_USER and CARROT_DB_PASSWORD.")

    return pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=db_user,
        password=db_password,
        database="carrot_market_db",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
    )


# 3. GET 요청의 JSON Body 검증
def read_body_value(data, name, expected_type):
    # JSON 객체에서 검증할 항목 추출
    value = data.get(name) if isinstance(data, dict) else None

    if expected_type is int:
        # ID 등 양의 정수만 허용 (bool은 int의 하위 타입이므로 정확한 타입 검사)
        valid = type(value) is int and value > 0
        error_message = f"Body에 올바른 {name}(양의 정수)를 지정하세요."
    elif expected_type is str:
        # 공백으로만 구성된 문자열은 허용하지 않음
        valid = isinstance(value, str) and bool(value.strip())
        error_message = f"Body에 올바른 {name}(빈 문자열이 아닌 문자열)를 지정하세요."
    elif expected_type is bool:
        valid = type(value) is bool
        error_message = f"Body에 올바른 {name}(true 또는 false)을 지정하세요."
    else:
        valid = type(value) is expected_type
        error_message = f"Body에 올바른 {name} 값을 지정하세요."

    if not valid:
        return None, (jsonify({"error": error_message}), 400)
    return value, None


def read_json_body():
    # Postman에서 Body > raw > JSON으로 전송해야 함
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return None, (jsonify({"error": "Body에 JSON 객체를 입력하세요."}), 400)
    return data, None


# 4. 홈 화면 API
@app.route("/api/home", methods=["GET"])
def get_home():
    data, error = read_json_body()
    if error is not None:
        return error
    user_id, error = read_body_value(data, "user_id", int)
    if error is not None:
        return error

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # 접속한 사용자의 활동 지역 조회
                cursor.execute(
                    """
                    SELECT u.region_id, CONCAT(r.city, ' ', r.neighborhood) AS user_address
                    FROM users u
                    JOIN regions r ON r.region_id = u.region_id
                    WHERE u.user_id = %s
                    """,
                    (user_id,),
                )
                user = cursor.fetchone()
                if user is None:
                    return jsonify({"error": "사용자를 찾을 수 없습니다."}), 404

                # 다른 사람이 보낸 읽지 않은 메시지가 있는 채팅방 수 집계
                cursor.execute(
                    """
                    SELECT COUNT(DISTINCT crr.room_id) AS unread_total
                    FROM chat_room_reads crr
                    JOIN chat_messages cm
                      ON cm.room_id = crr.room_id
                     AND cm.sender_id <> crr.user_id
                     AND (crr.last_read_message_id IS NULL
                          OR cm.message_id > crr.last_read_message_id)
                    WHERE crr.user_id = %s
                    """,
                    (user_id,),
                )
                unread_total = cursor.fetchone()["unread_total"]

                # 같은 지역의 게시글 조회 (대표 이미지, 전체 채팅방 수, 찜 수 포함)
                cursor.execute(
                    """
                    SELECT
                        p.post_id,
                        pi.image_url AS thumbnail,
                        p.title,
                        r.neighborhood,
                        (SELECT COUNT(*)
                         FROM chat_rooms cr
                         WHERE cr.post_id = p.post_id) AS chat_count,
                        (SELECT COUNT(*) FROM post_likes pl
                         WHERE pl.post_id = p.post_id) AS like_count,
                        p.price,
                        p.trade_status,
                        COALESCE(p.last_bumped_at, p.created_at) AS display_time,
                        p.is_direct_purchase
                    FROM posts p
                    JOIN regions r ON r.region_id = p.region_id
                    LEFT JOIN post_images pi
                      ON pi.post_id = p.post_id AND pi.image_order = 1
                    WHERE p.region_id = %s
                    ORDER BY display_time DESC, p.post_id DESC
                    """,
                    (user["region_id"],),
                )
                posts = cursor.fetchall()

        # MySQL의 DATETIME과 BOOLEAN을 JSON에 맞는 값으로 변환
        for post in posts:
            post["display_time"] = post["display_time"].isoformat(
                sep=" ", timespec="seconds"
            )
            post["is_direct_purchase"] = bool(post["is_direct_purchase"])

        response = {
            "user_address": user["user_address"],
            "unread_total": unread_total,
            "posts": posts,
        }
        return jsonify(response)
    except pymysql.MySQLError:
        app.logger.exception("MySQL 홈 화면 조회 실패")
        return jsonify({"error": "데이터베이스 조회에 실패했습니다."}), 500


# 5. 상품 게시글 상세 API
@app.route("/api/posts", methods=["GET"])
def get_post_detail():
    data, error = read_json_body()
    if error is not None:
        return error
    post_id, error = read_body_value(data, "post_id", int)
    if error is not None:
        return error

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # 상품·판매자·사진·찜·조회수를 하나의 SQL로 조회
                cursor.execute(
                    """
                    SELECT
                        (SELECT COUNT(*) FROM post_images pi
                         WHERE pi.post_id = p.post_id) AS image_count,
                        (SELECT GROUP_CONCAT(pi.image_url ORDER BY pi.image_order SEPARATOR ', ')
                         FROM post_images pi WHERE pi.post_id = p.post_id) AS image_list,
                        u.nickname AS seller_nickname,
                        r.neighborhood AS seller_address,
                        u.profile_image_url AS seller_profile,
                        u.manner_temp,
                        p.title,
                        p.price,
                        c.category_name,
                        COALESCE(p.last_bumped_at, p.created_at) AS display_time,
                        (p.last_bumped_at IS NOT NULL) AS is_bumped,
                        p.content,
                        (SELECT COUNT(*) FROM post_likes pl
                         WHERE pl.post_id = p.post_id) AS like_count,
                        (SELECT COUNT(*) FROM post_views pv
                         WHERE pv.post_id = p.post_id) AS view_count
                    FROM posts p
                    JOIN users u ON u.user_id = p.seller_id
                    JOIN regions r ON r.region_id = u.region_id
                    JOIN categories c ON c.category_id = p.category_id
                    WHERE p.post_id = %s
                    """,
                    (post_id,),
                )
                post = cursor.fetchone()

        if post is None:
            return jsonify({"error": "게시글을 찾을 수 없습니다."}), 404

        post["display_time"] = post["display_time"].isoformat(
            sep=" ", timespec="seconds"
        )
        post["manner_temp"] = float(post["manner_temp"])
        post["is_bumped"] = bool(post["is_bumped"])
        post["image_list"] = post["image_list"].split(", ") if post["image_list"] else []

        response = {
            "image_count": post["image_count"],
            "image_list": post["image_list"],
            "seller_nickname": post["seller_nickname"],
            "seller_address": post["seller_address"],
            "seller_profile": post["seller_profile"],
            "manner_temp": post["manner_temp"],
            "title": post["title"],
            "price": post["price"],
            "category_name": post["category_name"],
            "display_time": post["display_time"],
            "is_bumped": post["is_bumped"],
            "content": post["content"],
            "like_count": post["like_count"],
            "view_count": post["view_count"],
        }
        return jsonify(response)
    except pymysql.MySQLError:
        app.logger.exception("MySQL 상품 게시글 상세 조회 실패")
        return jsonify({"error": "데이터베이스 조회에 실패했습니다."}), 500


# 6. 채팅 목록 API
@app.route("/api/chats", methods=["GET"])
def get_chat_list():
    data, error = read_json_body()
    if error is not None:
        return error
    user_id, error = read_body_value(data, "user_id", int)
    if error is not None:
        return error

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # 존재하는 사용자 ID인지 확인
                cursor.execute(
                    "SELECT u.user_id FROM users u WHERE u.user_id = %s",
                    (user_id,),
                )
                if cursor.fetchone() is None:
                    return jsonify({"error": "사용자를 찾을 수 없습니다."}), 404

                # 구매자·판매자 어느 쪽으로 참여했든 채팅방 조회
                # CASE로 상대방을 찾아 최신 메시지와 안 읽은 개수를 반환
                cursor.execute(
                    """
                    SELECT
                        cr.room_id,
                        u.profile_image_url AS partner_profile,
                        u.nickname AS partner_nickname,
                        cm.created_at AS last_message_time,
                        CASE
                            WHEN cm.message_type = 'IMAGE' THEN '사진을 보냈습니다'
                            WHEN CHAR_LENGTH(cm.content) > 20
                                THEN CONCAT(LEFT(cm.content, 20), '...')
                            ELSE cm.content
                        END AS last_message_preview,
                        (SELECT COUNT(*)
                         FROM chat_messages cm2
                         WHERE cm2.room_id = cr.room_id
                           AND cm2.sender_id <> crr.user_id
                           AND (crr.last_read_message_id IS NULL
                                OR cm2.message_id > crr.last_read_message_id)) AS unread_count
                    FROM chat_rooms cr
                    JOIN posts p ON p.post_id = cr.post_id
                    JOIN chat_room_reads crr
                      ON crr.room_id = cr.room_id AND crr.user_id = %s
                    JOIN users u
                      ON u.user_id = CASE
                          WHEN cr.buyer_id = %s THEN p.seller_id
                          ELSE cr.buyer_id
                      END
                    JOIN chat_messages cm
                      ON cm.message_id = (
                          SELECT MAX(cm2.message_id)
                          FROM chat_messages cm2
                          WHERE cm2.room_id = cr.room_id
                      )
                    WHERE cr.buyer_id = %s OR p.seller_id = %s
                    ORDER BY cm.message_id DESC
                    """,
                    (user_id, user_id, user_id, user_id),
                )
                chats = cursor.fetchall()

        for chat in chats:
            chat["last_message_time"] = chat["last_message_time"].isoformat(
                sep=" ", timespec="seconds"
            )

        response = {
            "user_id": user_id,
            "chats": chats,
        }
        return jsonify(response)
    except pymysql.MySQLError:
        app.logger.exception("MySQL 채팅 목록 조회 실패")
        return jsonify({"error": "데이터베이스 조회에 실패했습니다."}), 500


# 7. 채팅방 상세 API
@app.route("/api/chats/detail", methods=["GET"])
def get_chat_detail():
    data, error = read_json_body()
    if error is not None:
        return error
    user_id, error = read_body_value(data, "user_id", int)
    if error is not None:
        return error
    room_id, error = read_body_value(data, "room_id", int)
    if error is not None:
        return error

    try:
        with get_connection() as conn:
            with conn.cursor() as cursor:
                # 채팅방이 존재하고 요청한 사용자가 참여자인지 확인
                cursor.execute(
                    """
                    SELECT
                        cr.room_id,
                        cr.post_id,
                        cr.buyer_id,
                        p.seller_id
                    FROM chat_rooms cr
                    JOIN posts p ON p.post_id = cr.post_id
                    WHERE cr.room_id = %s
                    """,
                    (room_id,),
                )
                room = cursor.fetchone()
                if room is None:
                    return jsonify({"error": "채팅방을 찾을 수 없습니다."}), 404
                if user_id not in (room["buyer_id"], room["seller_id"]):
                    return jsonify({"error": "이 채팅방의 참여자가 아닙니다."}), 403

                # 채팅 상대방과 거래 중인 게시글 정보 조회
                cursor.execute(
                    """
                    SELECT
                        u.nickname AS partner_nickname,
                        r.neighborhood AS partner_address,
                        u.manner_temp,
                        p.trade_status,
                        p.title,
                        p.price,
                        p.is_negotiable
                    FROM chat_rooms cr
                    JOIN posts p ON p.post_id = cr.post_id
                    JOIN users u
                      ON u.user_id = CASE
                          WHEN cr.buyer_id = %s THEN p.seller_id
                          ELSE cr.buyer_id
                      END
                    JOIN regions r ON r.region_id = u.region_id
                    WHERE cr.room_id = %s
                    """,
                    (user_id, room_id),
                )
                detail = cursor.fetchone()

                # 해당 채팅방의 메시지·이미지·좋아요 조회
                cursor.execute(
                    """
                    SELECT
                        cm.message_id,
                        cm.sender_id,
                        u.nickname AS sender,
                        cm.message_type,
                        cm.content,
                        (SELECT GROUP_CONCAT(cmi.image_url ORDER BY cmi.image_order SEPARATOR ', ')
                         FROM chat_message_images cmi
                         WHERE cmi.message_id = cm.message_id) AS images,
                        (SELECT COUNT(*) FROM message_likes ml
                         WHERE ml.message_id = cm.message_id) AS like_count,
                        cm.created_at
                    FROM chat_messages cm
                    JOIN users u ON u.user_id = cm.sender_id
                    WHERE cm.room_id = %s
                    ORDER BY cm.created_at, cm.message_id
                    """,
                    (room_id,),
                )
                messages = cursor.fetchall()

        detail["manner_temp"] = float(detail["manner_temp"])
        detail["is_negotiable"] = bool(detail["is_negotiable"])
        for message in messages:
            message["images"] = message["images"].split(", ") if message["images"] else []
            message["created_at"] = message["created_at"].isoformat(
                sep=" ", timespec="seconds"
            )

        response = {
            "room_id": room_id,
            "partner_nickname": detail["partner_nickname"],
            "partner_address": detail["partner_address"],
            "manner_temp": detail["manner_temp"],
            "trade_status": detail["trade_status"],
            "title": detail["title"],
            "price": detail["price"],
            "is_negotiable": detail["is_negotiable"],
            "messages": messages,
        }
        return jsonify(response)
    except pymysql.MySQLError:
        app.logger.exception("MySQL 채팅방 상세 조회 실패")
        return jsonify({"error": "데이터베이스 조회에 실패했습니다."}), 500


# 8. Flask 서버 실행
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
