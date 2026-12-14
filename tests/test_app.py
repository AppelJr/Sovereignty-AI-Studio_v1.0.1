import os
os.environ.setdefault('WEATHER_TEST_MODE', '1')

import pytest
from apps.dashboards.weather_dashboard import app
import apps.dashboards.weather_dashboard as weather_dashboard


@pytest.mark.asyncio
async def test_weather_endpoint():
    """Test the weather API endpoint returns valid data."""
    test_client = app.test_client()
    response = await test_client.get('/api/weather?city=London')
    assert response.status_code == 200
    data = await response.get_json()
    assert 'city' in data
    assert data['city'] == 'London'


@pytest.mark.asyncio
async def test_forecast_endpoint():
    """Test the forecast API endpoint returns valid data."""
    test_client = app.test_client()
    response = await test_client.get('/api/forecast?city=London')
    assert response.status_code == 200
    data = await response.get_json()
    assert isinstance(data, list)
    assert len(data) > 0

@pytest.mark.asyncio
async def test_missing_weather_provider_fails_closed(monkeypatch):
    monkeypatch.setattr(weather_dashboard, "WEATHER_TEST_MODE", False)
    monkeypatch.setattr(weather_dashboard, "API_KEY", None)
    response = await app.test_client().get("/api/weather?city=London")
    assert response.status_code == 503
    data = await response.get_json()
    assert data["code"] == "WEATHER_PROVIDER_NOT_CONFIGURED"
