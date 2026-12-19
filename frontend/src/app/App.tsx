import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { AppLayout } from './AppLayout'
import { AssetsPage } from '@/features/assets/AssetsPage'
import { CharacterDetailPage } from '@/features/characters/CharacterDetailPage'
import { CharactersPage } from '@/features/characters/CharactersPage'
import { JobsPage } from '@/features/jobs/JobsPage'
import { ProjectDetailPage } from '@/features/projects/ProjectDetailPage'
import { ProjectsPage } from '@/features/projects/ProjectsPage'
import { SettingsPage } from '@/features/settings/SettingsPage'
import { TaskCreatePage } from '@/features/tasks/TaskCreatePage'
import { TaskDetailPage } from '@/features/tasks/TaskDetailPage'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 2000,
      refetchOnWindowFocus: false,
    },
  },
})

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<ProjectsPage />} />
            <Route path="projects/:projectId" element={<ProjectDetailPage />} />
            <Route path="projects/:projectId/tasks/new" element={<TaskCreatePage />} />
            <Route path="tasks/:taskId" element={<TaskDetailPage />} />
            <Route path="characters" element={<CharactersPage />} />
            <Route path="characters/:characterId" element={<CharacterDetailPage />} />
            <Route path="assets" element={<AssetsPage />} />
            <Route path="jobs" element={<JobsPage />} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
