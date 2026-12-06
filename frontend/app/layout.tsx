import './globals.css'
import type { ReactNode } from 'react'

export const metadata = { title: 'AgriAI Advisor', description: 'Maize farming advisor for Malawi' }

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  )
}
