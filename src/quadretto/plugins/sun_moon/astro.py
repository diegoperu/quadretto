"""Sole e luna calcolati sul posto (D42), con formule pubbliche e senza dipendenze.

Sole: equazioni del NOAA Solar Calculator. Luna: J. Meeus, "Astronomical Algorithms", capitoli 48 (frazione
illuminata) e 49 (istanti delle quattro fasi, senza i piccoli termini planetari). Verificati nei test contro i valori
dell'US Naval Observatory: alba e tramonto entro 2 minuti, fasi entro 10.

Gli istanti sono sempre `datetime` in UTC.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass
from enum import Enum

_J2000 = dt.datetime(2000, 1, 1, 12, tzinfo=dt.timezone.utc)
_J2000_JD = 2451545.0
# Il centro del sole è 0,833° sotto l'orizzonte quando il bordo superiore appare o scompare (rifrazione compresa).
_SUNRISE_ZENITH = 90.833
SYNODIC_MONTH = 29.530588861


def _sin(degrees: float) -> float:
    return math.sin(math.radians(degrees))


def _cos(degrees: float) -> float:
    return math.cos(math.radians(degrees))


def _centuries(moment: dt.datetime) -> float:
    return (moment - _J2000).total_seconds() / 86400 / 36525


class Sky(Enum):
    NORMAL = "normal"
    ALWAYS_UP = "always_up"
    ALWAYS_DOWN = "always_down"


@dataclass(frozen=True)
class SunDay:
    sky: Sky
    sunrise: dt.datetime | None = None
    sunset: dt.datetime | None = None

    @property
    def length(self) -> dt.timedelta:
        if self.sunrise is None or self.sunset is None:
            return dt.timedelta(hours=24 if self.sky is Sky.ALWAYS_UP else 0)
        return self.sunset - self.sunrise


def _solar_position(t: float) -> tuple[float, float]:
    """(declinazione in gradi, equazione del tempo in minuti) al secolo giuliano `t`."""
    mean_long = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360
    anomaly = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    eccentricity = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centre = (
        _sin(anomaly) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + _sin(2 * anomaly) * (0.019993 - 0.000101 * t)
        + _sin(3 * anomaly) * 0.000289
    )
    node = 125.04 - 1934.136 * t
    apparent_long = mean_long + centre - 0.00569 - 0.00478 * _sin(node)
    mean_obliquity = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    obliquity = mean_obliquity + 0.00256 * _cos(node)
    declination = math.degrees(math.asin(_sin(obliquity) * _sin(apparent_long)))
    y = math.tan(math.radians(obliquity / 2)) ** 2
    equation = 4 * math.degrees(
        y * _sin(2 * mean_long)
        - 2 * eccentricity * _sin(anomaly)
        + 4 * eccentricity * y * _sin(anomaly) * _cos(2 * mean_long)
        - 0.5 * y * y * _sin(4 * mean_long)
        - 1.25 * eccentricity * eccentricity * _sin(2 * anomaly)
    )
    return declination, equation


def _hour_angle(latitude: float, declination: float) -> float | Sky:
    cosine = (_cos(_SUNRISE_ZENITH) / (_cos(latitude) * _cos(declination))
              - math.tan(math.radians(latitude)) * math.tan(math.radians(declination)))
    if cosine > 1:
        return Sky.ALWAYS_DOWN
    if cosine < -1:
        return Sky.ALWAYS_UP
    return math.degrees(math.acos(cosine))


def sun_day(day: dt.date, latitude: float, longitude: float) -> SunDay:
    """Alba e tramonto attorno al mezzogiorno solare del giorno `day` nel luogo indicato."""
    midnight = dt.datetime.combine(day, dt.time(), tzinfo=dt.timezone.utc)
    events = []
    for sign in (-1, 1):
        moment = midnight + dt.timedelta(minutes=720 - 4 * longitude)
        # Il secondo giro ricalcola il sole all'ora dell'evento e non a mezzogiorno.
        for _ in range(2):
            declination, equation = _solar_position(_centuries(moment))
            angle = _hour_angle(latitude, declination)
            if isinstance(angle, Sky):
                return SunDay(angle)
            moment = midnight + dt.timedelta(minutes=720 - 4 * longitude - equation + sign * 4 * angle)
        events.append(moment)
    return SunDay(Sky.NORMAL, events[0], events[1])


class Quarter(Enum):
    NEW = 0.0
    FIRST = 0.25
    FULL = 0.5
    LAST = 0.75


@dataclass(frozen=True)
class PhaseEvent:
    quarter: Quarter
    moment: dt.datetime


# (coefficiente in giorni, potenza di E, multipli di M, M', F) del capitolo 49.
_NEW_MOON = (
    (-0.40720, 0, 0, 1, 0), (0.17241, 1, 1, 0, 0), (0.01608, 0, 0, 2, 0), (0.01039, 0, 0, 0, 2),
    (0.00739, 1, -1, 1, 0), (-0.00514, 1, 1, 1, 0), (0.00208, 2, 2, 0, 0), (-0.00111, 0, 0, 1, -2),
    (-0.00057, 0, 0, 1, 2), (0.00056, 1, 1, 2, 0), (-0.00042, 0, 0, 3, 0), (0.00042, 1, 1, 0, 2),
    (0.00038, 1, 1, 0, -2), (-0.00024, 1, -1, 2, 0),
)
# La luna piena usa gli stessi argomenti con i primi coefficienti diversi.
_FULL_MOON = tuple(
    (coefficient, *term[1:])
    for coefficient, term in zip((-0.40614, 0.17302, 0.01614, 0.01043, 0.00734, -0.00515, 0.00209), _NEW_MOON)
) + _NEW_MOON[7:]
_QUARTER_MOON = (
    (-0.62801, 0, 0, 1, 0), (0.17172, 1, 1, 0, 0), (-0.01183, 1, 1, 1, 0), (0.00862, 0, 0, 2, 0),
    (0.00804, 0, 0, 0, 2), (0.00454, 1, -1, 1, 0), (0.00204, 2, 2, 0, 0), (-0.00180, 0, 0, 1, -2),
    (-0.00070, 0, 0, 1, 2), (-0.00040, 0, 0, 3, 0), (-0.00034, 1, -1, 2, 0), (0.00032, 1, 1, 0, 2),
    (0.00032, 1, 1, 0, -2), (-0.00028, 2, 2, 1, 0), (0.00027, 1, 1, 2, 0),
)


def _phase_moment(lunation: int, quarter: Quarter) -> dt.datetime:
    k = lunation + quarter.value
    t = k / 1236.85
    jde = 2451550.09766 + SYNODIC_MONTH * k + 0.00015437 * t**2 - 0.000000150 * t**3 + 0.00000000073 * t**4
    e = 1 - 0.002516 * t - 0.0000074 * t**2
    m = 2.5534 + 29.10535670 * k - 0.0000014 * t**2 - 0.00000011 * t**3
    mp = 201.5643 + 385.81693528 * k + 0.0107582 * t**2 + 0.00001238 * t**3
    f = 160.7108 + 390.67050284 * k - 0.0016118 * t**2 - 0.00000227 * t**3
    node = 124.7746 - 1.56375588 * k + 0.0020672 * t**2
    terms = {Quarter.NEW: _NEW_MOON, Quarter.FULL: _FULL_MOON}.get(quarter, _QUARTER_MOON)
    jde += sum(c * e**power * _sin(a * m + b * mp + d * f) for c, power, a, b, d in terms) - 0.00017 * _sin(node)
    if quarter in (Quarter.FIRST, Quarter.LAST):
        w = (0.00306 - 0.00038 * e * _cos(m) + 0.00026 * _cos(mp) - 0.00002 * _cos(mp - m)
             + 0.00002 * _cos(mp + m) + 0.00002 * _cos(2 * f))
        jde += w if quarter is Quarter.FIRST else -w
    # Il tempo delle effemeridi è avanti di circa 70 secondi sul tempo civile.
    return _J2000 + dt.timedelta(days=jde - _J2000_JD, seconds=-70)


def phase_events(start: dt.datetime, end: dt.datetime) -> list[PhaseEvent]:
    """Le fasi principali tra `start` ed `end`, in ordine di tempo."""
    first = math.floor((start - _J2000).days / SYNODIC_MONTH) - 2
    count = math.ceil((end - start).days / SYNODIC_MONTH) + 4
    events = [
        PhaseEvent(quarter, _phase_moment(lunation, quarter))
        for lunation in range(first, first + count)
        for quarter in Quarter
    ]
    return sorted((event for event in events if start <= event.moment <= end), key=lambda event: event.moment)


def illuminated_fraction(moment: dt.datetime) -> float:
    """Parte del disco illuminata, da 0 (nuova) a 1 (piena)."""
    t = _centuries(moment)
    elongation = 297.8501921 + 445267.1114034 * t - 0.0018819 * t**2
    sun = 357.5291092 + 35999.0502909 * t - 0.0001536 * t**2
    moon = 134.9633964 + 477198.8675055 * t + 0.0087414 * t**2
    angle = (180 - elongation - 6.289 * _sin(moon) + 2.100 * _sin(sun) - 1.274 * _sin(2 * elongation - moon)
             - 0.658 * _sin(2 * elongation) - 0.214 * _sin(2 * moon) - 0.110 * _sin(elongation))
    return (1 + _cos(angle)) / 2
