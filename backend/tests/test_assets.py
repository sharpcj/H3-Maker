"""M1 测试：素材上传/范围请求/删除、角色参考图、抖音链接导入（模拟）。"""

from __future__ import annotations

import io
import wave

from app.png_gen import render_png


def make_wav(seconds: float = 0.5, rate: int = 8000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return buf.getvalue()


def make_png(seed: int = 1) -> bytes:
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "t.png"
        render_png(path, width=64, height=64, seed=seed)
        return path.read_bytes()


def test_upload_asset_with_probe(client):
    response = client.post(
        "/api/v1/assets",
        files={"file": ("song.wav", make_wav(), "audio/wav")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["kind"] == "audio"
    assert body["media_info"]["duration_ms"] in (500, 501, 499)
    assert body["checksum"]


def test_asset_content_range(client):
    response = client.post("/api/v1/assets", files={"file": ("song.wav", make_wav(), "audio/wav")})
    asset_id = response.json()["id"]

    full = client.get(f"/api/v1/assets/{asset_id}/content")
    assert full.status_code == 200

    ranged = client.get(f"/api/v1/assets/{asset_id}/content", headers={"Range": "bytes=0-99"})
    assert ranged.status_code == 206
    assert ranged.headers["content-range"].startswith("bytes 0-99/")
    assert len(ranged.content) == 100


def test_delete_asset(client):
    response = client.post("/api/v1/assets", files={"file": ("song.wav", make_wav(), "audio/wav")})
    asset_id = response.json()["id"]
    assert client.delete(f"/api/v1/assets/{asset_id}").status_code == 204
    assert client.get(f"/api/v1/assets/{asset_id}").status_code == 404


def test_rename_asset(client):
    response = client.post("/api/v1/assets", files={"file": ("song.wav", make_wav(), "audio/wav")})
    asset_id = response.json()["id"]
    # 正常重命名（去除首尾空格）
    renamed = client.patch(f"/api/v1/assets/{asset_id}", json={"name": " 我的歌 "})
    assert renamed.status_code == 200
    assert renamed.json()["original_name"] == "我的歌"
    # 空白名称被拒绝
    assert client.patch(f"/api/v1/assets/{asset_id}", json={"name": "   "}).status_code == 422
    # 不存在的素材返回 404
    assert client.patch("/api/v1/assets/nope", json={"name": "x"}).status_code == 404


def test_asset_list_excludes_character_images(client, scheduler):
    # 角色参考图归图片素材页管理，不出现在媒体库列表
    character = client.post("/api/v1/characters", json={"name": "排除测试"}).json()
    cid = character["id"]
    upload = client.post(
        f"/api/v1/characters/{cid}/images",
        files={"file": ("ref.png", make_png(2), "image/png")},
    )
    image_asset_id = upload.json()["asset_id"]
    audio = client.post("/api/v1/assets", files={"file": ("song.wav", make_wav(), "audio/wav")})
    listed = {item["id"] for item in client.get("/api/v1/assets").json()["items"]}
    assert image_asset_id not in listed
    assert audio.json()["id"] in listed


def test_upload_asset_rejects_image_and_unknown(client):
    # 媒体素材仅支持音频与视频：图片被拒绝
    response = client.post("/api/v1/assets", files={"file": ("pic.png", make_png(2), "image/png")})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_kind"
    # 无法识别的类型同样拒绝
    response = client.post("/api/v1/assets", files={"file": ("data.xyz", b"junk", "application/octet-stream")})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "unsupported_type"


def test_character_images_flow(client, scheduler):
    character = client.post("/api/v1/characters", json={"name": "小夏", "tags": ["主角"]}).json()
    cid = character["id"]

    upload = client.post(
        f"/api/v1/characters/{cid}/images",
        files={"file": ("ref.png", make_png(3), "image/png")},
    )
    assert upload.status_code == 201
    image_id = upload.json()["id"]

    # 设置主参考图
    assert client.patch(f"/api/v1/characters/{cid}/images/{image_id}/primary").status_code == 200
    detail = client.get(f"/api/v1/characters/{cid}").json()
    assert detail["images"][0]["is_primary"] is True

    # 生成新参考图（模拟图片服务）
    generate = client.post(f"/api/v1/characters/{cid}/images/generate", json={"prompt": "舞台剪影"})
    assert generate.status_code == 202
    scheduler.run_once()
    scheduler._wait_in_flight()

    detail = client.get(f"/api/v1/characters/{cid}").json()
    generated = [img for img in detail["images"] if img["source"] == "generated"]
    assert len(generated) == 1


def test_character_group_and_image_reorder(client):
    character = client.post("/api/v1/characters", json={"name": "排序测试"}).json()
    cid = character["id"]
    g1 = client.post(f"/api/v1/characters/{cid}/groups", json={"name": "分组一"}).json()["id"]
    g2 = client.post(f"/api/v1/characters/{cid}/groups", json={"name": "分组二"}).json()["id"]

    # 分组排序
    assert client.post(f"/api/v1/characters/{cid}/groups/reorder",
                       json={"group_ids": [g2, g1]}).status_code == 200
    detail = client.get(f"/api/v1/characters/{cid}").json()
    assert [g["id"] for g in detail["groups"]] == [g2, g1]

    # 两张图上传到同一分组，新图应排在末尾
    first = client.post(f"/api/v1/characters/{cid}/images", data={"group_id": g2},
                        files={"file": ("a.png", make_png(2), "image/png")}).json()["id"]
    second = client.post(f"/api/v1/characters/{cid}/images", data={"group_id": g2},
                         files={"file": ("b.png", make_png(3), "image/png")}).json()["id"]
    detail = client.get(f"/api/v1/characters/{cid}").json()
    assert [img["id"] for img in detail["images"]] == [first, second]

    # 组内图片排序：交换后持久生效；与分区不匹配的列表被拒绝
    assert client.post(f"/api/v1/characters/{cid}/images/reorder",
                       json={"group_id": g2, "image_ids": [second, first]}).status_code == 200
    detail = client.get(f"/api/v1/characters/{cid}").json()
    assert [img["id"] for img in detail["images"]] == [second, first]
    assert client.post(f"/api/v1/characters/{cid}/images/reorder",
                       json={"group_id": None, "image_ids": [first]}).status_code == 422


def test_douyin_import_partial_and_retry(client, scheduler):
    client.post("/api/v1/providers", json={"capability": "media_import", "adapter_type": "mock_media_import",
                "name": "模拟测试", "config": {}, "is_default": True})
    # failvideo：视频部分模拟失败，音频成功 → partial
    create = client.post("/api/v1/imports", json={"name": "测试素材", "url": "https://v.douyin.example/failvideo"})
    assert create.status_code == 202
    scheduler.run_once()
    scheduler._wait_in_flight()

    imports = client.get("/api/v1/imports").json()
    record = imports[0]
    assert record["status"] == "partial"
    errors = [item for item in record["results"] if item.get("error")]
    assert errors and errors[0]["type"] == "video"

    # 有失败项可重试（提交重试任务）
    retry = client.post(f"/api/v1/imports/{record['id']}/retry")
    assert retry.status_code == 202

    # 正常链接：全部成功
    client.post("/api/v1/imports", json={"name": "测试素材", "url": "https://v.douyin.example/ok"})
    scheduler.run_once()
    scheduler._wait_in_flight()
    imports = client.get("/api/v1/imports").json()
    ok_record = next(r for r in imports if r["url"].endswith("/ok"))
    assert ok_record["status"] == "succeeded"
    assert all(item.get("asset_id") for item in ok_record["results"])
