import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface TaskState {
  taskId: string
  status: string
  progress: number
  currentStep: string
  videoUrl: string
  subtitleUrl: string
  error: string
}

export const useTaskStore = defineStore('task', () => {
  const current = ref<TaskState>({
    taskId: '',
    status: 'idle',
    progress: 0,
    currentStep: '',
    videoUrl: '',
    subtitleUrl: '',
    error: '',
  })

  function reset() {
    current.value = {
      taskId: '',
      status: 'idle',
      progress: 0,
      currentStep: '',
      videoUrl: '',
      subtitleUrl: '',
      error: '',
    }
  }

  return { current, reset }
})
