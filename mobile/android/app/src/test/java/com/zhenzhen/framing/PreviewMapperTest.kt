package com.zhenzhen.framing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * 坐标映射纯逻辑测试：旋转与中心裁切。
 */
class PreviewMapperTest {

    private val delta = 1e-6

    private fun box(centerX: Float, centerY: Float, half: Float = 10f) = FaceBox(
        left = centerX - half,
        top = centerY - half,
        right = centerX + half,
        bottom = centerY + half,
    )

    @Test
    fun 无裁切时帧中心映射到预览中心() {
        val geometry = FrameGeometry(
            frameWidth = 1000,
            frameHeight = 2000,
            rotationDegrees = 0,
            viewWidth = 1000,
            viewHeight = 2000,
        )
        val x = PreviewMapper.toPreviewNormalizedX(geometry, box(500f, 1000f))
        assertNotNull(x)
        assertEquals(0.5, x!!, delta)
    }

    @Test
    fun 旋转九十度把缓冲区坐标映射到正向坐标() {
        val geometry = FrameGeometry(1280, 720, 90, 1280, 720)
        val upright = PreviewMapper.toUpright(geometry, 100f, 50f)
        assertNotNull(upright)
        // 90° 顺时针：(x, y) -> (H - y, x)
        assertEquals(720f - 50f, upright!!.first, 1e-4f)
        assertEquals(100f, upright.second, 1e-4f)
    }

    @Test
    fun 旋转一百八十与二百七十度映射正确() {
        val g180 = FrameGeometry(1280, 720, 180, 1280, 720)
        val u180 = PreviewMapper.toUpright(g180, 100f, 50f)
        assertNotNull(u180)
        assertEquals(1280f - 100f, u180!!.first, 1e-4f)
        assertEquals(720f - 50f, u180.second, 1e-4f)

        val g270 = FrameGeometry(1280, 720, 270, 1280, 720)
        val u270 = PreviewMapper.toUpright(g270, 100f, 50f)
        assertNotNull(u270)
        // 270°：(x, y) -> (y, W - x)
        assertEquals(50f, u270!!.first, 1e-4f)
        assertEquals(1280f - 100f, u270.second, 1e-4f)
    }

    @Test
    fun 旋转后正向宽高互换() {
        val geometry = FrameGeometry(1280, 720, 90, 1080, 2400)
        val size = PreviewMapper.uprightSize(geometry)
        assertNotNull(size)
        assertEquals(720, size!!.first)
        assertEquals(1280, size.second)
    }

    @Test
    fun 中心裁切下正向中心仍映射到预览中心() {
        // 缓冲区 1280x720，旋转 90° 后正向 720x1280；预览 1080x2400 比例更窄，横向被裁切。
        val geometry = FrameGeometry(1280, 720, 90, 1080, 2400)
        // 正向 x = 720 - y，取 y = 360 得正向中心 x = 360。
        val x = PreviewMapper.toPreviewNormalizedX(geometry, box(0f, 360f))
        assertNotNull(x)
        assertEquals(0.5, x!!, delta)
    }

    @Test
    fun 中心裁切会把两侧裁到可见区域之外() {
        val geometry = FrameGeometry(1280, 720, 90, 1080, 2400)
        // 正向 x = 0（缓冲区 y = 720）应落在预览左边缘之外。
        val left = PreviewMapper.toPreviewNormalizedX(geometry, box(0f, 720f))
        assertNotNull(left)
        assertEquals(-0.125, left!!, delta)

        // 正向 x = 720（缓冲区 y = 0）应落在预览右边缘之外。
        val right = PreviewMapper.toPreviewNormalizedX(geometry, box(0f, 0f))
        assertNotNull(right)
        assertEquals(1.125, right!!, delta)
    }

    @Test
    fun 预览四分之一处的映射可反推验证() {
        val geometry = FrameGeometry(1280, 720, 90, 1080, 2400)
        // 目标预览 x = 0.25 对应正向 x = 216，即缓冲区 y = 720 - 216 = 504。
        val x = PreviewMapper.toPreviewNormalizedX(geometry, box(0f, 504f))
        assertNotNull(x)
        assertEquals(0.25, x!!, delta)
    }

    @Test
    fun 纵向裁切不影响横向归一化位置() {
        // 预览比帧更宽：纵向被裁切，横向应等比铺满，中心仍在 0.5。
        val geometry = FrameGeometry(1000, 1000, 0, 2000, 1000)
        val center = PreviewMapper.toPreviewNormalizedX(geometry, box(500f, 500f))
        assertNotNull(center)
        assertEquals(0.5, center!!, delta)

        val left = PreviewMapper.toPreviewNormalizedX(geometry, box(0f, 500f))
        assertNotNull(left)
        assertEquals(0.0, left!!, delta)
    }

    @Test
    fun 非法几何返回空值() {
        val badRotation = FrameGeometry(1280, 720, 45, 1080, 2400)
        assertNull(PreviewMapper.toPreviewNormalizedX(badRotation, box(100f, 100f)))

        val zeroView = FrameGeometry(1280, 720, 90, 0, 2400)
        assertNull(PreviewMapper.toPreviewNormalizedX(zeroView, box(100f, 100f)))

        val zeroFrame = FrameGeometry(0, 720, 90, 1080, 2400)
        assertNull(PreviewMapper.toPreviewNormalizedX(zeroFrame, box(100f, 100f)))
    }

    @Test
    fun 非法人脸框返回空值() {
        val geometry = FrameGeometry(1000, 2000, 0, 1000, 2000)
        val nan = FaceBox(Float.NaN, 0f, Float.NaN, 10f)
        assertNull(PreviewMapper.toPreviewNormalizedX(geometry, nan))
    }
}
