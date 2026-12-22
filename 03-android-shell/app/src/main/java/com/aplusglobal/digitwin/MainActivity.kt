package com.aplusglobal.digitwin

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.*
import com.aplusglobal.digitwin.net.SessionStore
import com.aplusglobal.digitwin.ui.ChatScreen
import com.aplusglobal.digitwin.ui.LoginScreen

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            MaterialTheme {
                Surface {
                    var signedIn by remember { mutableStateOf(SessionStore.isAuthenticated) }
                    if (signedIn) {
                        ChatScreen(onSignedOut = { signedIn = false })
                    } else {
                        LoginScreen(onAuthenticated = { signedIn = true })
                    }
                }
            }
        }
    }
}
