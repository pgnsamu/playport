package com.playport.server

import org.junit.Assert.*
import org.junit.Test

class ClusterSettingsTest {
    @Test
    fun defaultsMatchTheRoundPanel() {
        val c = ClusterSettings(emptyMap()).display()
        assertEquals(1080, c.widthPixels)
        assertEquals(1080, c.heightPixels)
        assertEquals(127, c.widthPhysicalMm)
        assertEquals(127, c.heightPhysicalMm)
        assertEquals(30, c.fps)
        assertEquals(0, c.primaryInputDevice)
    }

    @Test
    fun physicalSizeAndPixelsVaryIndependently() {
        val a = ClusterSettings(mapOf("CLUSTER_RESOLUTION" to "1440")).display()
        val b = ClusterSettings(mapOf("CLUSTER_WIDTH_MM" to "100", "CLUSTER_HEIGHT_MM" to "100")).display()
        assertEquals(1440, a.widthPixels)
        assertEquals(127, a.heightPhysicalMm)
        assertEquals(1080, b.heightPixels)
        assertEquals(100, b.widthPhysicalMm)
    }

    @Test
    fun markerMovesSafeAreaWithoutChangingResolution() {
        val map = mapOf("CLUSTER_SAFE" to "100,100,100,100", "CLUSTER_MARKER_X" to "100", "CLUSTER_MARKER_Y" to "540")
        val c = ClusterSettings(map).display()
        val area = c.safeArea!!
        assertEquals(0, area.left)
        assertEquals(880, area.right)
        assertEquals(100, area.top)
        assertEquals(100, area.bottom)
        assertEquals(1080, c.widthPixels)
    }

    @Test
    fun invalidSettingsFailBeforeNegotiation() {
        for ((key, value) in listOf("FPS" to "31", "RESOLUTION" to "-1", "SAFE" to "200,0,950,0", "CODEC" to "VP9")) {
            assertThrows(IllegalArgumentException::class.java) {
                ClusterSettings(mapOf("CLUSTER_$key" to value)).display()
            }
        }
    }
}
