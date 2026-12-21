<script setup>
import { ref } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import {
  VideoCamera as IconVideoCamera,
  List as IconList,
  Setting as IconSetting,
  Monitor as IconMonitor,
  Upload as IconUpload,
} from '@element-plus/icons-vue'

const router = useRouter()
const route = useRoute()

const menuItems = [
  { path: '/monitor', label: '实时监控', icon: IconVideoCamera },
  { path: '/analyze', label: '视频分析', icon: IconUpload },
  { path: '/logs', label: '报警日志', icon: IconList },
  { path: '/settings', label: '系统配置', icon: IconSetting },
  { path: '/status', label: '系统状态', icon: IconMonitor },
]

const activeMenu = ref(route.path)
</script>

<template>
  <el-container style="height: 100vh">
    <el-header style="background: #409eff; color: #fff; line-height: 60px; display: flex; align-items: center; padding: 0 20px;">
      <h2 style="margin: 0; font-size: 20px;">暖守 · 跌倒监测系统</h2>
    </el-header>
    <el-container>
      <el-aside width="200px" style="background: #f5f7fa; border-right: 1px solid #e4e7ed;">
        <el-menu
          :default-active="activeMenu"
          @select="(index) => { activeMenu = index; router.push(index) }"
          style="border-right: none;"
        >
          <el-menu-item v-for="item in menuItems" :key="item.path" :index="item.path">
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.label }}</span>
          </el-menu-item>
        </el-menu>
      </el-aside>
      <el-main style="background: #f0f2f5; padding: 20px;">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style>
body { margin: 0; }
</style>
