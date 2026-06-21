<template>
  <router-view v-slot="{ Component }">
    <keep-alive include="Home">
      <component :is="Component" />
    </keep-alive>
  </router-view>
</template>

<script setup>
</script>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  background-color: #f7f8fa;
  color: #323233;
}

.page-container {
  min-height: 100vh;
  padding-bottom: 60px;
}

/* === 全局强制 Toast/Notify 可见样式 ===
   Vant 4 的 .van-popup 默认 background 是 var(--van-white) (白色)，
   在某些 CSS 级联场景下 .van-notify--success 的绿色 background 输掉，
   表现成"白底白字不可见"。这里 !important 兜底，确保提示永远可见。 */
.van-toast,
.van-notify,
.van-toast__text,
.van-notify__text {
  color: #fff !important;
}
.van-toast {
  background: rgba(0, 0, 0, 0.7) !important;
}
.van-notify {
  background: #323233 !important;  /* 深灰兜底（覆盖 .van-popup 白底） */
}
.van-notify--success { background: var(--van-success-color) !important; }
.van-notify--fail    { background: var(--van-danger-color) !important; }
.van-notify--primary { background: var(--van-primary-color) !important; }
.van-notify--warning { background: var(--van-warning-color) !important; }
</style>
