package com.yawmiyati.app.ui.utils

import android.Manifest
import android.location.LocationManager
import android.location.LocationRequest
import android.os.Build

// ── Device location: approximate only ──────────────────────────────────────────
// The app never asks for or uses precise location (no ACCESS_FINE_LOCATION, no GPS, no high accuracy):
// the map only needs the worker's area.

/** The only location permission the app requests. */
const val LOCATION_PERMISSION: String = Manifest.permission.ACCESS_COARSE_LOCATION

/** Balanced power (about a city block or coarser), never high accuracy. Used on Android 12+ requests. */
@Suppress("InlinedApi")
const val LOCATION_QUALITY: Int = LocationRequest.QUALITY_BALANCED_POWER_ACCURACY

/**
 * Providers that work with approximate location only, tried in order. The network provider everywhere;
 * from Android 12 also the fused provider, which hands an app with approximate location a coarsened fix.
 * GPS is never used (before Android 12 it needs the precise permission, which the app does not hold).
 */
@Suppress("InlinedApi")
fun approximateLocationProviders(sdkInt: Int = Build.VERSION.SDK_INT): List<String> =
    if (sdkInt >= Build.VERSION_CODES.S) listOf(LocationManager.NETWORK_PROVIDER, LocationManager.FUSED_PROVIDER)
    else listOf(LocationManager.NETWORK_PROVIDER)

data class CityLatLng(val lat: Double, val lng: Double)

private val CITY_COORDS: Map<String, CityLatLng> = mapOf(
    "غزة"         to CityLatLng(31.5017, 34.4668),
    "مدينة غزة"   to CityLatLng(31.5017, 34.4668),
    "خانيونس"     to CityLatLng(31.3428, 34.3064),
    "خان يونس"    to CityLatLng(31.3428, 34.3064),
    "رفح"         to CityLatLng(31.2912, 34.2498),
    "جباليا"      to CityLatLng(31.5279, 34.4913),
    "جبالية"      to CityLatLng(31.5279, 34.4913),
    "دير البلح"   to CityLatLng(31.4176, 34.3478),
    "بيت لاهيا"   to CityLatLng(31.5543, 34.5003),
    "بيت حانون"   to CityLatLng(31.5381, 34.5320),
    "النصيرات"    to CityLatLng(31.4390, 34.3710),
    "البريج"      to CityLatLng(31.4560, 34.3793),
    "المغازي"     to CityLatLng(31.4640, 34.3680),
    "رام الله"    to CityLatLng(31.9038, 35.2034),
    "القدس"       to CityLatLng(31.7683, 35.2137),
    "الخليل"      to CityLatLng(31.5326, 35.0998),
    "نابلس"       to CityLatLng(32.2211, 35.2544),
    "جنين"        to CityLatLng(32.4633, 35.2962),
    "طولكرم"      to CityLatLng(32.3100, 35.0289),
    "قلقيلية"     to CityLatLng(32.1876, 34.9704),
    "بيت لحم"     to CityLatLng(31.7054, 35.2024),
    "أريحا"       to CityLatLng(31.8579, 35.4612),
    "طوباس"       to CityLatLng(32.3205, 35.3677),
    "سلفيت"       to CityLatLng(32.0842, 35.1829),
)

fun cityLatLng(city: String): CityLatLng {
    CITY_COORDS[city]?.let { return it }
    for ((key, coords) in CITY_COORDS) {
        if (city.contains(key) || key.contains(city)) return coords
    }
    return CityLatLng(31.5017, 34.4668) // default: central Gaza
}
