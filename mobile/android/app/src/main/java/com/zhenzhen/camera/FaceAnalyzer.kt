package com.zhenzhen.camera

import android.os.SystemClock
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.face.FaceDetection
import com.google.mlkit.vision.face.FaceDetector
import com.google.mlkit.vision.face.FaceDetectorOptions
import com.zhenzhen.framing.FaceBox
import com.zhenzhen.framing.FrameGeometry
import com.zhenzhen.framing.GuidanceEngine
import com.zhenzhen.framing.PreviewMapper
import java.util.concurrent.atomic.AtomicLong

/**
 * 最新帧人脸分析器。
 *
 * - 背压策略由调用方设为 [ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST]，本类只处理最新帧。
 * - 每帧处理结束或失败都会关闭 [ImageProxy]。
 * - 不保存任何帧，不识别身份：只使用人脸框位置，不使用特征点、分类或轮廓。
 * - 时间戳取分析入口时刻（[SystemClock.elapsedRealtime]），避免依赖各机型不同的帧时间戳基准；
 *   由此「分析超时」表示「从拿到帧到结果产出」的耗时。
 */
class FaceAnalyzer(
    private val sessionId: Long,
    private val previewSizeProvider: () -> Pair<Int, Int>,
    private val onObservation: (GuidanceEngine.Observation) -> Unit,
    private val onFailure: (Long) -> Unit,
) : ImageAnalysis.Analyzer {

    private val detector: FaceDetector = FaceDetection.getClient(
        FaceDetectorOptions.Builder()
            .setPerformanceMode(FaceDetectorOptions.PERFORMANCE_MODE_FAST)
            .setLandmarkMode(FaceDetectorOptions.LANDMARK_MODE_NONE)
            .setClassificationMode(FaceDetectorOptions.CLASSIFICATION_MODE_NONE)
            .setContourMode(FaceDetectorOptions.CONTOUR_MODE_NONE)
            .setMinFaceSize(MIN_FACE_SIZE)
            .build()
    )

    private var processedFrames = 0L
    private var rateWindowStartMillis = 0L

    /** 实测分析帧率（每秒更新一次），供状态栏显示。 */
    @Volatile
    var analysisFps: Double = 0.0
        private set

    override fun analyze(image: ImageProxy) {
        val mediaImage = image.image
        if (mediaImage == null) {
            image.close()
            onFailure(sessionId)
            return
        }

        // 序号取进程级单调计数：相机重新绑定后新分析器实例继续递增，
        // 旧会话残留的回调序号更小，会被引擎丢弃，不会混入新会话。
        val frameSequence = globalSequence.incrementAndGet()
        val frameMillis = SystemClock.elapsedRealtime()
        val (viewWidth, viewHeight) = previewSizeProvider()
        val geometry = FrameGeometry(
            frameWidth = image.width,
            frameHeight = image.height,
            rotationDegrees = image.imageInfo.rotationDegrees,
            viewWidth = viewWidth,
            viewHeight = viewHeight,
        )
        val rotationDegrees = image.imageInfo.rotationDegrees

        try {
            detector.process(InputImage.fromMediaImage(mediaImage, rotationDegrees))
                .addOnSuccessListener { faces ->
                    recordProcessedFrame(frameMillis)
                    if (faces.size == 1) {
                        val box = faces[0].boundingBox
                        val normalizedX = PreviewMapper.toPreviewNormalizedX(
                            geometry,
                            FaceBox(
                                left = box.left.toFloat(),
                                top = box.top.toFloat(),
                                right = box.right.toFloat(),
                                bottom = box.bottom.toFloat(),
                            ),
                        )
                        if (normalizedX == null) {
                            onFailure(sessionId)
                        } else {
                            onObservation(
                                GuidanceEngine.Observation(
                                    sessionId = sessionId,
                                    sequence = frameSequence,
                                    timestampMillis = frameMillis,
                                    faceCount = 1,
                                    previewCenterX = normalizedX,
                                )
                            )
                        }
                    } else {
                        onObservation(
                            GuidanceEngine.Observation(
                                sessionId = sessionId,
                                sequence = frameSequence,
                                timestampMillis = frameMillis,
                                faceCount = faces.size,
                                previewCenterX = null,
                            )
                        )
                    }
                }
                .addOnFailureListener { onFailure(sessionId) }
                .addOnCompleteListener { image.close() }
        } catch (t: Throwable) {
            image.close()
            onFailure(sessionId)
        }
    }

    /** 释放检测器资源。 */
    fun release() {
        detector.close()
    }

    private fun recordProcessedFrame(nowMillis: Long) {
        processedFrames += 1
        if (rateWindowStartMillis == 0L) {
            rateWindowStartMillis = nowMillis
            return
        }
        val elapsed = nowMillis - rateWindowStartMillis
        if (elapsed >= RATE_WINDOW_MILLIS) {
            analysisFps = processedFrames * 1000.0 / elapsed.toDouble()
            processedFrames = 0L
            rateWindowStartMillis = nowMillis
        }
    }

    private companion object {
        const val MIN_FACE_SIZE = 0.15f
        const val RATE_WINDOW_MILLIS = 1000L

        /** 进程级单调序号，跨分析器实例共享。 */
        val globalSequence = AtomicLong(0L)
    }
}
