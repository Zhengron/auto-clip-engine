import apiClient from './client'

export function getDashboardStats() {
  return apiClient.get('/dashboard/stats')
}

export function getDashboardTrends() {
  return apiClient.get('/dashboard/trends')
}
