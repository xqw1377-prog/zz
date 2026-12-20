package com.zhenzhen.camera

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Surface
import android.view.View
import android.widget.Button
import android.widget.ImageView
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import com.zhenzhen.framing.CaptureRotation
import com.zhenzhen.framing.GuidanceArrow
import com.zhenzhen.framing.GuidanceEngine
import com.zhenzhen.framing.GuidanceMessage
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

/**
 * ZZ-P2-011 单人取景原型入口。
 *
 * 竖屏、后置主摄、默认 1×。只做「单人水平居中」引导：
 * 不做自动快门、语音、景点评分或机位推断。
 * 所有分析在手机本地完成；不保存帧、不入相册、不上传。
 *
 * 会话隔离：每次相机绑定、停止、销毁都会开启新会话（[beginSession]），
 * 旧会话的分析成功/失败、相机绑定与拍摄回调一律丢弃，并释放其图片与 Bitmap。
 * 进入后台时同步清除拍摄预览与 Bitmap，回到前台不会看到上一会话的照片。
 */
class MainActivity : AppCompatActivity() {

    private lateinit var previewView: PreviewView
    private lateinit var arrowText: TextView
    private lateinit var guidanceText: TextView
    private lateinit var statusText: TextView
    private lateinit var shutterButton: Button
    private lateinit var capturedImage: ImageView

    private val engine = GuidanceEngine()
    private var analyzer: FaceAnalyzer? = null
    private var imageCapture: ImageCapture? = null
    private var cameraProvider: ProcessCameraProvider? = null
    private var cameraExecutor: ExecutorService? = null
    private var capturedBitmap: Bitmap? = null
    private var isCapturing: Boolean = false

    /** 当前相机会话；任何绑定、停止、销毁都会递增，使旧回调失效。 */
    private var sessionId: Long = 0L

    private val tickHandler = Handler(Looper.getMainLooper())
    private val tickRunnable = object : Runnable {
        override fun run() {
            engine.onTick(SystemClock.elapsedRealtime())
            render()
            tickHandler.postDelayed(this, TICK_INTERVAL_MILLIS)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        previewView = findViewById(R.id.previewView)
        arrowText = findViewById(R.id.arrowText)
        guidanceText = findViewById(R.id.guidanceText)
        statusText = findViewById(R.id.statusText)
        shutterButton = findViewById(R.id.shutterButton)
        capturedImage = findViewById(R.id.capturedImage)

        cameraExecutor = Executors.newSingleThreadExecutor()

        shutterButton.setOnClickListener { takePicture() }
        capturedImage.setOnClickListener { dismissCapturedPreview() }

        render()
        if (!hasCameraPermission()) {
            ActivityCompat.requestPermissions(
                this,
                arrayOf(Manifest.permission.CAMERA),
                REQUEST_CAMERA_PERMISSION,
            )
        }
    }

    override fun onStart() {
        super.onStart()
        // 相机只在前景绑定；onStop 已解绑，回到前台时重新绑定。
        if (hasCameraPermission()) {
            startCamera()
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != REQUEST_CAMERA_PERMISSION) return
        if (grantResults.isNotEmpty() && grantResults[0] == PackageManager.PERMISSION_GRANTED) {
            startCamera()
        } else {
            // 相机拒权：状态栏明确显示，指引清空，不进入取景。
            beginSession()
            render()
            statusText.text = getString(R.string.status_permission_denied)
        }
    }

    override fun onResume() {
        super.onResume()
        // 仅恢复超时巡检；相机绑定由 onStart 负责。
        startTicking()
    }

    override fun onPause() {
        super.onPause()
        stopTicking()
    }

    override fun onStop() {
        super.onStop()
        stopTicking()
        // 后台释放：使旧会话失效，解绑全部相机用例，指引清空，状态栏可验证。
        beginSession()
        cameraProvider?.unbindAll()
        analyzer?.release()
        analyzer = null
        isCapturing = false
        // 后台同时清除拍摄预览并释放 Bitmap，避免回到前台时出现上一会话的照片。
        dismissCapturedPreview()
        render()
        statusText.text = getString(R.string.status_camera_released)
    }

    override fun onDestroy() {
        super.onDestroy()
        stopTicking()
        beginSession()
        cameraProvider?.unbindAll()
        analyzer?.release()
        analyzer = null
        cameraExecutor?.shutdown()
        cameraExecutor = null
        dismissCapturedPreview()
    }

    private fun hasCameraPermission(): Boolean {
        return ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) ==
            PackageManager.PERMISSION_GRANTED
    }

    /** 开启新会话：旧会话的回调从此失效，方向与就绪清空。 */
    private fun beginSession(): Long {
        sessionId += 1
        engine.startSession(sessionId)
        return sessionId
    }

    private fun isCurrentSession(session: Long): Boolean = session == sessionId

    private fun startCamera() {
        val session = beginSession()
        val future = ProcessCameraProvider.getInstance(this)
        future.addListener({
            // 异步绑定返回时会话可能已失效：不得绑定，也不得更新界面。
            if (!isCurrentSession(session)) return@addListener
            val provider = try {
                future.get()
            } catch (t: Throwable) {
                engine.onFailure(session)
                render()
                statusText.text = getString(R.string.status_camera_error)
                return@addListener
            }
            cameraProvider = provider

            val preview = Preview.Builder()
                .setTargetRotation(Surface.ROTATION_0)
                .build()
            preview.setSurfaceProvider(previewView.surfaceProvider)

            val analysis = ImageAnalysis.Builder()
                .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST)
                .setOutputImageRotationEnabled(true)
                .setTargetRotation(Surface.ROTATION_0)
                .build()

            val executor = cameraExecutor ?: return@addListener
            val newAnalyzer = FaceAnalyzer(
                sessionId = session,
                previewSizeProvider = { previewView.width to previewView.height },
                onObservation = { observation ->
                    runOnUiThread {
                        if (!isCurrentSession(session)) return@runOnUiThread
                        engine.onObservation(observation, SystemClock.elapsedRealtime())
                        render()
                    }
                },
                onFailure = { failedSession ->
                    runOnUiThread {
                        if (!isCurrentSession(failedSession)) return@runOnUiThread
                        engine.onFailure(failedSession)
                        render()
                    }
                },
            )
            analyzer?.release()
            analyzer = newAnalyzer
            analysis.setAnalyzer(executor, newAnalyzer)

            val capture = ImageCapture.Builder()
                .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                .setTargetRotation(Surface.ROTATION_0)
                .build()
            imageCapture = capture

            try {
                provider.unbindAll()
                provider.bindToLifecycle(
                    this,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    analysis,
                    capture,
                )
                statusText.text = getString(R.string.status_camera_ready)
                startTicking()
            } catch (t: Throwable) {
                engine.onFailure(session)
                render()
                statusText.text = getString(R.string.status_camera_error)
            }
        }, ContextCompat.getMainExecutor(this))
    }

    /** 手动快门：独立可用。原始输出仅在内存中复核，不入相册、不裁修。 */
    private fun takePicture() {
        val capture = imageCapture ?: return
        val executor = cameraExecutor ?: return
        // 连续点击保护：上一次拍摄未结束前不再发起新的拍摄。
        if (isCapturing) return
        val session = sessionId
        isCapturing = true
        capture.takePicture(
            executor,
            object : ImageCapture.OnImageCapturedCallback() {
                override fun onCaptureSuccess(image: ImageProxy) {
                    // 过期会话：只释放图片，不解码、不更新界面与拍摄状态。
                    if (!isCurrentSession(session)) {
                        image.close()
                        return
                    }
                    val bitmap = decodeInMemory(image)
                    image.close()
                    runOnUiThread {
                        if (!isCurrentSession(session)) {
                            bitmap?.recycle()
                            return@runOnUiThread
                        }
                        isCapturing = false
                        if (bitmap == null) {
                            statusText.text = getString(R.string.status_capture_failed)
                        } else {
                            showCapturedPreview(bitmap)
                        }
                    }
                }

                override fun onError(exception: ImageCaptureException) {
                    runOnUiThread {
                        if (!isCurrentSession(session)) return@runOnUiThread
                        isCapturing = false
                        statusText.text = getString(R.string.status_capture_failed)
                    }
                }
            },
        )
    }

    /**
     * 在内存中解码拍摄结果。
     *
     * 方向：只按 CameraX 的 [ImageProxy.getImageInfo] 旋转角度旋转一次，
     * 不解析 EXIF，避免重复旋转；旋转只做整像素换位，不裁切、不缩放、不改色。
     */
    private fun decodeInMemory(image: ImageProxy): Bitmap? {
        return try {
            val buffer = image.planes[0].buffer
            val bytes = ByteArray(buffer.remaining())
            buffer.get(bytes)
            val decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return null
            val degrees = CaptureRotation.normalizedDegrees(image.imageInfo.rotationDegrees)
            if (!CaptureRotation.requiresRotation(degrees)) return decoded
            val matrix = Matrix().apply { postRotate(degrees.toFloat()) }
            val rotated = Bitmap.createBitmap(decoded, 0, 0, decoded.width, decoded.height, matrix, false)
            if (rotated !== decoded) decoded.recycle()
            rotated
        } catch (t: Throwable) {
            null
        }
    }

    private fun showCapturedPreview(bitmap: Bitmap) {
        capturedBitmap?.recycle()
        capturedBitmap = bitmap
        capturedImage.setImageBitmap(bitmap)
        capturedImage.visibility = View.VISIBLE
        statusText.text = getString(R.string.status_capture_ok)
    }

    private fun dismissCapturedPreview() {
        capturedImage.visibility = View.GONE
        capturedImage.setImageDrawable(null)
        capturedBitmap?.recycle()
        capturedBitmap = null
    }

    private fun startTicking() {
        tickHandler.removeCallbacks(tickRunnable)
        tickHandler.post(tickRunnable)
    }

    private fun stopTicking() {
        tickHandler.removeCallbacks(tickRunnable)
    }

    /** 箭头与文字都来自同一个 [engine.current]，保证二者一致。 */
    private fun render() {
        val state = engine.current
        arrowText.text = when (state.arrow) {
            GuidanceArrow.LEFT -> getString(R.string.arrow_left)
            GuidanceArrow.RIGHT -> getString(R.string.arrow_right)
            GuidanceArrow.NONE -> ""
        }
        guidanceText.text = when (state.message) {
            GuidanceMessage.NONE -> ""
            GuidanceMessage.WAITING_FOR_PERSON -> getString(R.string.guidance_waiting)
            GuidanceMessage.TURN_LEFT -> getString(R.string.guidance_turn_left)
            GuidanceMessage.TURN_RIGHT -> getString(R.string.guidance_turn_right)
            GuidanceMessage.CENTERED -> getString(R.string.guidance_centered)
            GuidanceMessage.PAUSED_MULTIPLE -> getString(R.string.guidance_paused)
        }
        val fps = analyzer?.analysisFps ?: 0.0
        if (fps > 0.0 && statusText.text == getString(R.string.status_camera_ready)) {
            // 帧率只作为辅助信息，不覆盖权限/释放等关键状态。
            statusText.text = getString(R.string.status_camera_ready_with_fps, fps)
        }
    }

    private companion object {
        const val REQUEST_CAMERA_PERMISSION = 1001
        const val TICK_INTERVAL_MILLIS = 100L
    }
}
