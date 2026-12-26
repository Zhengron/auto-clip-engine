import apiClient from './client'

export function listTemplates() {
  return apiClient.get('/templates/')
}
