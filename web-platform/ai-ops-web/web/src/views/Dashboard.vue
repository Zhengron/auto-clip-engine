<script setup lang="ts">
import { NCard, NGrid, NGi, NStatistic } from 'naive-ui'
</script>

<template>
  <div style="padding:16px">
    <h2>数据中心</h2>
    <NGrid :cols="4" :x-gap="12" style="margin-top:16px">
      <NGi><NCard><NStatistic label="总任务数" :value="0" /></NCard></NGi>
      <NGi><NCard><NStatistic label="已完成" :value="0" /></NCard></NGi>
      <NGi><NCard><NStatistic label="失败" :value="0" /></NCard></NGi>
      <NGi><NCard><NStatistic label="总成片时长(min)" :value="0" /></NCard></NGi>
    </NGrid>
  </div>
</template>
