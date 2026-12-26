import { defineStore } from 'pinia'
import { ref } from 'vue'

export interface SOPRule {
  id?: number
  category: string
  rule_key: string
  rule_value: string
  enforcement: string
  description: string
}

export const useSOPStore = defineStore('sop', () => {
  const rules = ref<SOPRule[]>([])

  function setRules(r: SOPRule[]) {
    rules.value = r
  }

  return { rules, setRules }
})
