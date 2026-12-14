package com.liveaicapture.mvp.network

import com.liveaicapture.mvp.data.AnalyzeEvent
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.atomic.AtomicReference

/** Exercise the actual NDJSON client against a bounded local HTTP response. */
class AnalyzeGuidanceContractTest {
    @Test fun preservesNaturalInstructionAndNullableOverlay() = runBlocking {
        val failures=AtomicReference<Throwable?>()
        ServerSocket(0,1,InetAddress.getLoopbackAddress()).use { server ->
            val worker=Thread {
                try {
                    server.accept().use { socket ->
                        socket.soTimeout=3000
                        val reader=socket.getInputStream().bufferedReader()
                        var length=0
                        while(true) {
                            val line=reader.readLine() ?: break
                            if(line.isEmpty())break
                            if(line.startsWith("Content-Length:",ignoreCase=true))length=line.substringAfter(':').trim().toInt()
                        }
                        val request=CharArray(length)
                        var offset=0
                        while(offset<length) {
                            val read=reader.read(request,offset,length-offset)
                            if(read<0)break
                            offset+=read
                        }
                        assertTrue(String(request).contains("\"guidance_intent\":\"refine\""))
                        val body="""
                            {"type":"guidance","state":"adjust","observation":"人物头后有灯杆","action_type":"change_viewpoint","needs_visual_recheck":false}
                            {"type":"strategy","grid":"none","target_point_norm":null}
                            {"type":"ui","text":"向左一点，避开人物头后的灯杆","level":"info"}
                            {"type":"guidance","state":"ready","action_type":"hold","optional_instruction":"可选：稍微侧身，让姿态更自然","needs_visual_recheck":false}
                            {"type":"done"}
                        """.trimIndent().plus("\n").toByteArray()
                        val output=socket.getOutputStream()
                        output.write("HTTP/1.1 200 OK\r\nContent-Type: application/x-ndjson\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
                        output.write(body);output.flush()
                    }
                } catch(error:Throwable) { failures.set(error) }
            }.apply { isDaemon=true;start() }
            val events=mutableListOf<AnalyzeEvent>()
            AnalyzeApiClient().analyze(
                serverUrl="http://127.0.0.1:${server.localPort}",bearerToken="test-only",imageBase64="test-image",
                rotationDegrees=0,lensFacing="back",exposureCompensation=0,captureMode="portrait",sceneHint="portrait",
                previousTipText="",frameStable=true,stabilityScore=1f,guidanceIntent="refine",onRawLine={},onEvent={events.add(it)})
            worker.join(3000)
            assertFalse(worker.isAlive)
            failures.get()?.let { throw it }
            assertEquals("change_viewpoint",(events[0] as AnalyzeEvent.Guidance).actionType)
            assertFalse((events[0] as AnalyzeEvent.Guidance).needsVisualRecheck)
            assertNull((events[1] as AnalyzeEvent.Strategy).targetPoint)
            assertEquals("向左一点，避开人物头后的灯杆",(events[2] as AnalyzeEvent.Ui).text)
            assertEquals("可选：稍微侧身，让姿态更自然",(events[3] as AnalyzeEvent.Guidance).optionalInstruction)
            assertEquals(AnalyzeEvent.Done,events[4])
        }
    }
}
