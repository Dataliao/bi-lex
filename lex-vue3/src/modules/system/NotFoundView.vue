<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<template>
  <div class="nf">
    <div class="wb-card nf__card">
      <p class="nf__code">404</p>
      <h1 class="nf__title">这个地址没有页面</h1>
      <p class="wb-muted nf__desc">
        测试台只有一个入口：输入问题、跑一次、看链路。如果是从旧链接进来的，用下面的按钮回去。
      </p>
      <div class="nf__actions">
        <el-button type="primary" @click="router.push('/')">回到测试台</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.nf {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 60px 16px;
}

.nf__card {
  max-width: 460px;
  padding: 36px 32px;
  text-align: center;
}

.nf__code {
  font-family: var(--wb-mono);
  font-size: 40px;
  line-height: 1;
  color: var(--wb-border-strong);
  margin-bottom: 12px;
}

.nf__title {
  font-size: 16px;
  font-weight: 500;
  margin-bottom: 8px;
}

.nf__desc {
  line-height: 1.7;
}

.nf__actions {
  display: flex;
  justify-content: center;
  gap: 8px;
  margin-top: 20px;
}
</style>
