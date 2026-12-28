package com.playport.server

import com.shilapi.xcertplay.airplay.VideoCodec
import java.io.DataOutputStream
import java.net.StandardProtocolFamily
import java.net.UnixDomainSocketAddress
import java.nio.channels.Channels
import java.nio.channels.ServerSocketChannel
import java.nio.channels.SocketChannel
import java.nio.file.Files
import java.nio.file.Path
import java.nio.file.StandardCopyOption
import java.nio.file.attribute.PosixFilePermissions
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import kotlin.concurrent.thread

/** Optional local reader. Only the writer thread touches the socket or requests recovery. */
internal class ClusterTap(private val dir: Path, private val recover: () -> Unit) : AutoCloseable {
    private val path = dir.resolve("111.sock")
    private val listener: ServerSocketChannel
    private val queue = ArrayBlockingQueue<Picture>(8)
    private val received = AtomicLong()
    private val bytes = AtomicLong()
    private val drops = AtomicLong()
    private val stops = AtomicLong()
    private val resets = AtomicLong()
    @Volatile private var peer: SocketChannel? = null
    @Volatile private var config: ByteArray? = null
    @Volatile private var writingSince = 0L
    @Volatile private var waiting = true

    private class Picture(val time: Long, val data: ByteArray, val setup: ByteArray?)

    init {
        require(Files.isDirectory(dir) && !Files.isSymbolicLink(dir) &&
            Files.getPosixFilePermissions(dir) == PosixFilePermissions.fromString("rwx------") &&
            Files.getOwner(dir).name == System.getProperty("user.name")) { "CLUSTER_LAB requires an owned private directory (0700)" }
        listener = ServerSocketChannel.open(StandardProtocolFamily.UNIX)
        try {
            listener.bind(UnixDomainSocketAddress.of(path))
        } catch (error: Exception) {
            listener.close()
            throw error
        }
        thread(name = "cluster-writer", isDaemon = true) { serve() }
        thread(name = "cluster-stats", isDaemon = true) {
            while (listener.isOpen) {
                val start = writingSince
                if (start != 0L && System.nanoTime() - start > 2_000_000_000L) peer?.close()
                val stats = """{"pid":${ProcessHandle.current().pid()},"frames":$received,"bytes":$bytes,"drops":$drops,"stops":$stops,"connections":$resets,"queue":${queue.size}}"""
                runCatching {
                    val temp = Files.writeString(dir.resolve("server.tmp"), stats)
                    Files.move(temp, dir.resolve("server.json"), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
                }
                Thread.sleep(500)
            }
        }
    }

    fun configure(codec: VideoCodec, data: ByteArray) {
        if (codec != VideoCodec.H264 || data.size < 7 || data[0].toInt() != 1) {
            config = null
            queue.clear()
        } else {
            config = data
        }
        waiting = true
    }

    fun reset() {
        config = null
        waiting = true
        queue.clear()
        stops.incrementAndGet()
    }

    fun offer(keyframe: Boolean, data: ByteArray) {
        received.incrementAndGet()
        bytes.addAndGet(data.size.toLong())
        if (peer == null) return
        val setup = config
        if (setup == null || (waiting && !keyframe)) {
            drops.incrementAndGet()
            return
        }
        if (!queue.offer(Picture(System.nanoTime(), data, if (keyframe) setup else null))) {
            drops.addAndGet(queue.size + 1L)
            queue.clear()
            waiting = true
        } else if (keyframe) waiting = false
    }

    private fun serve() {
        while (listener.isOpen) {
            try {
                listener.accept().use { socket ->
                    queue.clear()
                    waiting = true
                    peer = socket
                    resets.incrementAndGet()
                    val out = DataOutputStream(Channels.newOutputStream(socket))
                    var nextRequest = 0L
                    while (listener.isOpen) {
                        val now = System.nanoTime()
                        if (waiting && now >= nextRequest) {
                            runCatching(recover)
                            nextRequest = now + 2_000_000_000L
                        }
                        val frame = queue.poll(500, TimeUnit.MILLISECONDS) ?: continue
                        writingSince = System.nanoTime()
                        out.writeLong(frame.time)
                        out.writeInt(frame.setup?.size ?: 0)
                        out.writeInt(frame.data.size)
                        frame.setup?.let(out::write)
                        out.write(frame.data)
                        writingSince = 0
                    }
                }
            } catch (_: java.io.IOException) {
                // A slow or disconnected reader can join again at the next IDR.
            } finally {
                peer = null
                writingSince = 0
            }
        }
    }

    override fun close() {
        listener.close()
        peer?.close()
        Files.deleteIfExists(path)
    }
}
