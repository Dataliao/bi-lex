import { createPinia } from 'pinia'
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'

// 顺序有意义：组件库样式先落地，Token 覆写才能盖住它的 `:root` 变量
import 'element-plus/dist/index.css'
import '@/shared/styles/tokens.css'
import '@/shared/styles/base.css'

import App from './App.vue'
import router from './router'

const app = createApp(App)
app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn })
app.mount('#app')
