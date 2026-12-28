package com.playport.server

import com.shilapi.xcertplay.airplay.VideoCodec
import java.io.DataInputStream
import java.net.StandardProtocolFamily
import java.net.UnixDomainSocketAddress
import java.nio.channels.Channels
import java.nio.channels.SocketChannel
import java.nio.file.Files
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.Assert.*
import org.junit.Test

class ClusterTapTest {
    @Test(timeout = 5000)
    fun joinsAtAnIdrAndReplaysConfigAfterReconnect() {
        val dir = Files.createTempDirectory("tap")
        val socket = dir.resolve("111.sock")
        val setup = byteArrayOf(1, 100, 0, 40, -1, -31, 0, 2, 103, 1, 1, 0, 2, 104, 1)
        val idr = byteArrayOf(0, 0, 0, 1, 101, 2)
        val delta = byteArrayOf(0, 0, 0, 1, 65, 3)
        var waiting = CountDownLatch(1)
        try {
            ClusterTap(dir) { waiting.countDown() }.use { tap ->
                tap.configure(VideoCodec.H264, setup)
                repeat(2) {
                    waiting = CountDownLatch(1)
                    SocketChannel.open(StandardProtocolFamily.UNIX).use { client ->
                        client.connect(UnixDomainSocketAddress.of(socket))
                        assertTrue(waiting.await(2, TimeUnit.SECONDS))
                        tap.offer(false, delta)
                        tap.offer(true, idr)
                        tap.offer(false, delta)
                        val input = DataInputStream(Channels.newInputStream(client))
                        for ((config, data) in listOf(setup to idr, byteArrayOf() to delta)) {
                            assertTrue(input.readLong() > 0)
                            assertEquals(config.size, input.readInt())
                            assertEquals(data.size, input.readInt())
                            assertArrayEquals(config, input.readNBytes(config.size))
                            assertArrayEquals(data, input.readNBytes(data.size))
                        }
                    }
                    tap.offer(true, idr)
                }
            }
            assertFalse(Files.exists(socket))
        } finally {
            dir.toFile().deleteRecursively()
        }
    }
}
