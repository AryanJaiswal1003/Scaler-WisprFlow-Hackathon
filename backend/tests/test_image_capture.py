import io
from PIL import Image
from PIL.ExifTags import Base, IFD
from test_api import auth, client


def _jpeg(gps: dict | None, description: str | None = None) -> bytes:
    image = Image.new("RGB", (32, 24), "red")
    exif = Image.Exif()
    if description is not None:
        exif[270] = description
    if gps is not None:
        exif[Base.Make] = "FieldCam"
        exif[Base.Model] = "FC-1"
        exif.get_ifd(IFD.Exif)[Base.DateTimeOriginal] = "2024:06:15 08:30:00"
        info = exif.get_ifd(IFD.GPSInfo)
        info.update(gps)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    return buffer.getvalue()


def _located() -> bytes:
    return _jpeg({
        1: "N",
        2: (12.0, 30.0, 0.0),
        3: "E",
        4: (77.0, 36.0, 0.0),
        5: 0,
        6: 920.5,
        16: "T",
        17: 180.0,
        31: 4.5,
    })


def _draft(client, headers, location="Test location"):
    return client.post("/api/v1/complaint-drafts", headers=headers, json={"category": "streetlight", "description": "Streetlight out on the corner", "location": location}).json()


def _upload(client, headers, draft_id, data, name="photo.jpg"):
    return client.post("/api/v1/evidence", headers=headers, data={"draft_id": draft_id, "consent": "true"}, files={"file": (name, data, "image/jpeg")})


def test_embedded_gps_fills_an_empty_draft_and_stays_out_of_the_stored_image(client):
    owner = auth(client, "gps-owner@example.com")
    draft = _draft(client, owner)
    uploaded = _upload(client, owner, draft["id"], _located())
    assert uploaded.status_code == 201
    saved = client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=owner).json()
    assert saved["location"] == "Test location"
    assert saved["latitude"] == 12.5
    assert saved["longitude"] == 77.6
    assert saved["location_source"] == "gps"
    assert saved["location_uncertainty_m"] == 4.5
    assert saved["version"] == uploaded.json()["draft_version"]
    capture = client.get(f"/api/v1/evidence/{uploaded.json()['id']}", headers=owner).json()["capture"]
    assert capture["latitude"] == 12.5 and capture["longitude"] == 77.6
    assert capture["altitude_m"] == 920.5
    assert capture["heading_degrees"] == 180 and capture["heading_reference"] == "T"
    assert capture["horizontal_accuracy_m"] == 4.5
    assert capture["captured_at"] == "2024:06:15 08:30:00"
    assert capture["camera_make"] == "FieldCam" and capture["camera_model"] == "FC-1"
    content = client.get(f"/api/v1/evidence/{uploaded.json()['id']}/content", headers=owner)
    with Image.open(io.BytesIO(content.content)) as sanitized:
        assert not sanitized.getexif()
    assessment = client.post(f"/api/v1/evidence/{uploaded.json()['id']}/analyze", headers=owner).json()
    text = " ".join(assessment["observations"])
    assert "12.5" in text and "77.6" in text and "FieldCam FC-1" in text
    assert assessment["classification_available"] is False
    assert any("do not confirm the issue location" in item for item in assessment["limitations"])
    moved = _jpeg({1: "S", 2: (1.0, 0.0, 0.0), 3: "W", 4: (2.0, 0.0, 0.0)})
    assert _upload(client, owner, draft["id"], moved).status_code == 201
    again = client.get(f"/api/v1/complaint-drafts/{draft['id']}", headers=owner).json()
    assert again["latitude"] == 12.5 and again["longitude"] == 77.6 and again["location_source"] == "gps"


def test_missing_gps_and_an_existing_point_are_left_unchanged(client):
    owner = auth(client, "plain-owner@example.com")
    empty = _draft(client, owner)
    plain = _jpeg(None, description="near the park by the signal")
    assert _upload(client, owner, empty["id"], plain).status_code == 201
    saved = client.get(f"/api/v1/complaint-drafts/{empty['id']}", headers=owner).json()
    assert saved["latitude"] is None and saved["longitude"] is None and saved["location_source"] is None
    assert saved["location"] == "Test location"
    chosen = _draft(client, owner, location="Citizen landmark")
    edited = client.patch(f"/api/v1/complaint-drafts/{chosen['id']}", headers=owner, json={"category": "streetlight", "description": "Streetlight out on the corner", "location": "Citizen landmark", "latitude": 12.97, "longitude": 77.59, "location_source": "manual", "location_uncertainty_m": 25})
    assert edited.status_code == 200
    assert _upload(client, owner, chosen["id"], _located()).status_code == 201
    kept = client.get(f"/api/v1/complaint-drafts/{chosen['id']}", headers=owner).json()
    assert kept["latitude"] == 12.97 and kept["longitude"] == 77.59
    assert kept["location_source"] == "manual" and kept["location_uncertainty_m"] == 25
    assert kept["location"] == "Citizen landmark"


def test_southern_and_western_refs_are_negative():
    from app.image_capture import read_capture
    raw = _jpeg({1: "S", 2: (12.0, 30.0, 0.0), 3: "W", 4: (77.0, 36.0, 0.0)})
    capture = read_capture(raw)
    assert capture["latitude"] == -12.5
    assert capture["longitude"] == -77.6
