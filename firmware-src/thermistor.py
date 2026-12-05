# =========================================================
# THERMISTOR
# =========================================================
import math
from machine import ADC

from config import (ADC_PIN, R_FIXED, VCC, R0, T0, B, ADC_OVERSAMPLE,
                    COOLANT_MIN_C, COOLANT_MAX_C)

adc = ADC(ADC_PIN)


def read_ntc_resistance():
    raw = 0
    for _ in range(ADC_OVERSAMPLE):
        raw += adc.read_u16()
    raw /= ADC_OVERSAMPLE
    vout = (raw / 65535) * VCC
    vout = max(0.001, min(VCC - 0.001, vout))
    return (R_FIXED * vout) / (VCC - vout)


def resistance_to_celsius(r):
    if r <= 0:
        return None
    inv_t = (1.0 / T0) + (1.0 / B) * math.log(r / R0)
    return (1.0 / inv_t) - 273.15


def read_temperature():
    """Coolant in celsius, or None when the divider is not reading a thermistor."""
    celsius = resistance_to_celsius(read_ntc_resistance())
    if celsius is None or not (COOLANT_MIN_C <= celsius <= COOLANT_MAX_C):
        return None
    return celsius


# The last smoothed reading, exactly the number on the display, or None while
# there is not one. Set by the main loop, and kept here because the PC asks
# for it - see ?W in link.py - and what a fan curve wants is the smoothed
# figure, not a raw sample that jitters by a tenth either way.
coolant_c = None
