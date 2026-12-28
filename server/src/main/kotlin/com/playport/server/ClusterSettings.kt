package com.playport.server

import com.shilapi.xcertplay.airplay.AirPlayDisplayConfig
import com.shilapi.xcertplay.airplay.AirPlayInsets
import com.shilapi.xcertplay.airplay.CarPlayClusterDisplay

/** Read once per process, before the phone asks for /info. No changes to saved display settings. */
internal class ClusterSettings(private val env: Map<String, String> = System.getenv()) {
    private fun number(name: String, default: Int, range: IntRange): Int {
        val raw = env["CLUSTER_$name"] ?: return default
        return requireNotNull(raw.toIntOrNull()?.takeIf { it in range }) { "Invalid CLUSTER_$name ($range)" }
    }

    val codec = env["CLUSTER_CODEC"]?.uppercase()?.replace("HEVC", "H265")?.also { require(it in setOf("H264", "H265")) }

    fun display(): AirPlayDisplayConfig {
        val size = number("RESOLUTION", 1080, 480..3840)
        val width = number("WIDTH", size, 480..3840)
        val height = number("HEIGHT", size, 480..3840)
        val scale = number("SCALE", 100, 25..100)
        val fps = number("FPS", 30, 30..60)
        require(fps % 5 == 0) { "CLUSTER_FPS must be a multiple of 5" }
        val mode = when (env["CLUSTER_MODE"]?.uppercase()) {
            null, "MAP" -> CarPlayClusterDisplay.Content.MAP
            "INSTRUMENTS" -> CarPlayClusterDisplay.Content.INSTRUMENTS
            "TURN_CARD" -> CarPlayClusterDisplay.Content.TURN_CARD
            else -> error("Invalid CLUSTER_MODE")
        }
        val base = CarPlayClusterDisplay.config(width, height, scale, content = mode)
        val w = base.widthPixels
        val h = base.heightPixels
        val insets = env["CLUSTER_SAFE"]?.let { raw ->
            val values = raw.split(',').map { it.trim().toInt() }
            require(values.size == 4 && values.all { it >= 0 && it < maxOf(w, h) })
            val (left, top, right, bottom) = values
            require(left + right < w && top + bottom < h)
            AirPlayInsets(top, bottom, left, right)
        } ?: base.safeArea!!
        val x = number("MARKER_X", (w + insets.left - insets.right) / 2, 1 until w)
        val y = number("MARKER_Y", (h + insets.top - insets.bottom) / 2, 1 until h)
        val halfW = minOf((w - insets.left - insets.right) / 2, x, w - x)
        val halfH = minOf((h - insets.top - insets.bottom) / 2, y, h - y)
        val area = if ("CLUSTER_MARKER_X" in env || "CLUSTER_MARKER_Y" in env) {
            require(halfW > 0 && halfH > 0)
            AirPlayInsets(y - halfH, h - y - halfH, x - halfW, w - x - halfW)
        } else insets
        return base.copy(
            fps = fps, safeArea = area,
            widthPhysicalMm = number("WIDTH_MM", 127, 1..2000),
            heightPhysicalMm = number("HEIGHT_MM", 127, 1..2000),
        )
    }
}
