from decimal import Decimal
from math import pi

import pytest
from fastapi.testclient import TestClient

from app.api.catalog import repository
from app.core.geo import fixed_distance, LATITUDE, LONGITUDE
from app.main import app
from app.repositories.catalog_repository import escape_like
from app.services.catalog_service import numeric
from app.repositories.catalog_repository import SCORE
from sqlalchemy import create_engine, text


@pytest.mark.parametrize('initial,scores,expected', [
    (4,[3,5],4), (None,[3,5],4), (4,[],4), (None,[],None),
    (4,[5],25/6),
])
def test_rating_formula(initial, scores, expected):
    # Execute the actual arithmetic expression without needing a MySQL server.
    with create_engine('sqlite://').connect() as connection:
        result = connection.scalar(text('SELECT '+SCORE+''' FROM
            (SELECT :initial initial_score) d CROSS JOIN
            (SELECT :total score_sum, :count rating_count) a'''),
            dict(initial=initial,total=sum(scores),count=len(scores)))
    assert result == (pytest.approx(expected) if expected is not None else None)


def test_distance():
    assert fixed_distance(LATITUDE, LONGITUDE) == 0
    assert fixed_distance(LATITUDE + .001, LONGITUDE) == pytest.approx(6371000*pi/180000)
    assert fixed_distance(-LATITUDE, LONGITUDE-180) == pytest.approx(6371000*pi)


def test_literal_pattern_and_decimal():
    assert escape_like('a!%_') == '%a!!!%!_%'
    assert numeric(Decimal('1.25')) == 1.25
    assert numeric(None) is None


@pytest.fixture
def client():
    # Validation must finish before any catalog query; no MySQL required.
    app.dependency_overrides[repository] = lambda: None
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.mark.parametrize('url', [
    '/api/dishes?channel=unknown', '/api/dishes?category_id=1',
    '/api/dishes?page=1', '/api/dishes?page_size=20',
    '/api/dishes?channel=cheap&category_id=0',
    '/api/dishes?channel=latest&page=0', '/api/dishes?channel=nearby&page_size=101',
    '/api/restaurants?page_size=0', '/api/restaurants?page=abc',
    '/api/dishes/not-an-id', '/api/restaurants/not-an-id',
    '/api/search', '/api/search?q=   ', '/api/search?q=' + 'a'*51,
    '/api/search?q=x&page=0', '/api/search?q=x&page_size=101',
])
def test_validation(client, url):
    response = client.get(url)
    assert response.status_code == 400
    assert response.json()['error']['code'] == 'VALIDATION_ERROR'
    assert response.json()['request_id'] == response.headers['x-request-id']
