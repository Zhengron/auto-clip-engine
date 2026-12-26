import apiClient from './client'

export interface CreateTaskRequest {
  material_paths: string[]
  script_text: string
  template_id: string
  reference_video?: string
  subtitle_style?: object
  bgm_style?: string
}

export interface TaskResponse {
  task_id: string
  status: string
  progress: number
  current_step: string
  result?: { video_url: string; subtitle_url: string; cover_url: string }
  error?: string
}

export function createTask(data: CreateTaskRequest) {
  return apiClient.post<TaskResponse>('/tasks/', data)
}

export function getTaskStatus(taskId: string) {
  return apiClient.get<TaskResponse>(`/tasks/${taskId}`)
}

export function listTasks(params: { page: number; page_size: number }) {
  return apiClient.get('/tasks/', { params })
}

export function deleteTask(taskId: string) {
  return apiClient.delete(`/tasks/${taskId}`)
}
