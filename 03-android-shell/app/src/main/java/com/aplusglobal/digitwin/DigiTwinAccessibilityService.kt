package com.aplusglobal.digitwin

import android.accessibilityservice.AccessibilityService
import android.view.accessibility.AccessibilityEvent

/** Non-automating skeleton. No message reading or sending is implemented. */
class DigiTwinAccessibilityService : AccessibilityService() {
    override fun onServiceConnected() { /* intentionally empty */ }
    override fun onAccessibilityEvent(event: AccessibilityEvent?) { /* intentionally empty */ }
    override fun onInterrupt() { /* intentionally empty */ }
}
