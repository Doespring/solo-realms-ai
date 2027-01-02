"""Tests for World Builder: user map/handout upload, 0-RUB PyMuPDF PDF extraction, and draft->campaign transfer."""
import io
import pymupdf
from PIL import Image
from solo.storage import Store
from solo.campaign_assets import (
    save_uploaded_image,
    list_assets,
    delete_asset,
    extract_pdf_locally,
    transfer_assets,
)


def _make_sample_png(w=400, h=300, color=(90, 120, 80)) -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', (w, h), color).save(buf, format='PNG')
    return buf.getvalue()


def _make_sample_pdf_with_map() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Chapter 1. Old Lighthouse Tavern. Cellar Map.")
    page.insert_image(pymupdf.Rect(72, 120, 472, 420), stream=_make_sample_png(420, 300))
    # Tiny 40x40 decorative icon -> should be filtered out automatically!
    page.insert_image(pymupdf.Rect(72, 450, 112, 490), stream=_make_sample_png(40, 40, (200, 180, 100)))
    raw = doc.tobytes()
    doc.close()
    return raw


def test_user_upload_delete_and_transfer(tmp_path):
    store = Store(str(tmp_path / 'wb.sqlite3'))
    saved = save_uploaded_image(
        store, 'wb-draft-1', _make_sample_png(500, 350), 'dungeon_map.png',
        kind='tactical_map', title='Подземелье маяка', description='Каменный зал с колоннами',
    )
    assert saved['kind'] == 'tactical_map'
    assert saved['url'].startswith('/api/assets-media/wb-draft-1/')

    data = list_assets(store, 'wb-draft-1')
    assert len(data['assets']) == 1

    # Transfer to campaign
    tr = transfer_assets(store, 'wb-draft-1', 'camp-123')
    assert len(tr['assets']) == 1
    assert tr['assets'][0]['title'] == 'Подземелье маяка'

    # Delete from draft
    assert delete_asset(store, 'wb-draft-1', saved['id']) is True
    assert len(list_assets(store, 'wb-draft-1')['assets']) == 0


def test_pymupdf_extracts_map_and_filters_tiny_icons():
    pdf_bytes = _make_sample_pdf_with_map()
    full_text, imgs, pages = extract_pdf_locally(pdf_bytes, max_images=10)
    assert pages == 1
    assert 'Old Lighthouse Tavern' in full_text
    assert len(imgs) == 1  # 420x300 map extracted, 40x40 icon filtered out!
    assert imgs[0]['page'] == 1 and imgs[0]['width'] >= 400
