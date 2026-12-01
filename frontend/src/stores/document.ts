import { defineStore } from 'pinia'
import { ref } from 'vue'

import {
  deleteDocument as deleteDocumentApi,
  listDocuments,
  uploadDocument,
} from '@/api/documents'
import type { Document } from '@/types'

export const useDocumentStore = defineStore('document', () => {
  const documents = ref<Document[]>([])
  const loading = ref(false)
  const uploading = ref(false)

  async function fetchDocuments() {
    loading.value = true
    try {
      documents.value = await listDocuments()
    } finally {
      loading.value = false
    }
  }

  async function upload(file: File, description?: string) {
    uploading.value = true
    try {
      await uploadDocument(file, description)
      await fetchDocuments()
    } finally {
      uploading.value = false
    }
  }

  async function remove(id: number) {
    await deleteDocumentApi(id)
    await fetchDocuments()
  }

  return { documents, loading, uploading, fetchDocuments, upload, remove }
})
