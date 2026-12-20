package com.zhenzhen.framing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * 拍摄结果旋转纯逻辑测试：只覆盖 0 / 90 / 180 / 270，非法角度不旋转。
 */
class CaptureRotationTest {

    @Test
    fun 支持的角度原样返回() {
        assertEquals(0, CaptureRotation.normalizedDegrees(0))
        assertEquals(90, CaptureRotation.normalizedDegrees(90))
        assertEquals(180, CaptureRotation.normalizedDegrees(180))
        assertEquals(270, CaptureRotation.normalizedDegrees(270))
    }

    @Test
    fun 不支持的角度按零处理() {
        assertEquals(0, CaptureRotation.normalizedDegrees(45))
        assertEquals(0, CaptureRotation.normalizedDegrees(-90))
        assertEquals(0, CaptureRotation.normalizedDegrees(360))
        assertEquals(0, CaptureRotation.normalizedDegrees(1))
    }

    @Test
    fun 只有非零角度才需要旋转() {
        assertFalse(CaptureRotation.requiresRotation(0))
        assertFalse(CaptureRotation.requiresRotation(45))
        assertTrue(CaptureRotation.requiresRotation(90))
        assertTrue(CaptureRotation.requiresRotation(180))
        assertTrue(CaptureRotation.requiresRotation(270))
    }

    @Test
    fun 九十与二百七十度互换宽高() {
        assertEquals(200 to 100, CaptureRotation.rotatedSize(100, 200, 90))
        assertEquals(200 to 100, CaptureRotation.rotatedSize(100, 200, 270))
    }

    @Test
    fun 零与一百八十度保持宽高() {
        assertEquals(100 to 200, CaptureRotation.rotatedSize(100, 200, 0))
        assertEquals(100 to 200, CaptureRotation.rotatedSize(100, 200, 180))
    }

    @Test
    fun 非法角度不改变宽高() {
        assertEquals(100 to 200, CaptureRotation.rotatedSize(100, 200, 45))
    }
}
