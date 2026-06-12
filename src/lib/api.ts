import axios from 'axios';

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export const auth = {
  login: async (email: string, password: string) => {
    const params = new URLSearchParams();
    params.append('username', email);
    params.append('password', password);
    const { data } = await api.post('/token', params, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
    });
    if (data.access_token) {
      localStorage.setItem('token', data.access_token);
    }
    return data;
  },
  signup: async (payload: any) => {
    const { data } = await api.post('/auth/signup', payload);
    return data;
  },
  getOfficer: async (email: string) => {
    const { data } = await api.get('/officers', { params: { email } });
    return data;
  },
  getSession: () => {
    const token = localStorage.getItem('token');
    if (!token) return null;
    try {
      const payload = JSON.parse(atob(token.split('.')[1]));
      return { user: { email: payload.sub, ...payload } };
    } catch (e) {
      return null;
    }
  },
  logout: () => {
    localStorage.removeItem('token');
  }
};

export const workers = {
  list: async (filters?: any) => {
    const { data } = await api.get('/workers', { params: filters });
    return data;
  },
  create: async (payload: any) => {
    const { data } = await api.post('/workers', payload);
    return data;
  },
  verifyAadhaar: async (aadhaar: string) => {
    const { data } = await api.post('/workers/verify-aadhaar', { aadhaar_number: aadhaar });
    return data;
  }
};

export const projects = {
  list: async (filters?: any) => {
    const { data } = await api.get('/projects', { params: filters });
    return data;
  },
  create: async (payload: any) => {
    const { data } = await api.post('/projects', payload);
    return data;
  },
  approve: async (id: number, role: string) => {
    const { data } = await api.put(`/projects/${id}/approve`, { role });
    return data;
  },
  assignWorkers: async (id: number, workerIds: (number | string)[], officerId: number) => {
    const { data } = await api.post(`/projects/${id}/assign`, {
      worker_ids: workerIds,
      officer_id: officerId
    });
    return data;
  },
  getAssignedWorkers: async (id: number | string) => {
    const { data } = await api.get(`/projects/${id}/workers`);
    return data;
  }
};

export const attendance = {
  list: async (filters?: any) => {
    const { data } = await api.get('/attendance', { params: filters });
    return data;
  },
  mark: async (payload: any) => {
    const { data } = await api.post('/attendance', payload);
    return data;
  }
};

export const wages = {
  list: async (filters?: any) => {
    const { data } = await api.get('/wages', { params: filters });
    return data;
  },
  calculate: async (params: any) => {
    const { data } = await api.post('/wages/calculate', params);
    return data;
  },
  approve: async (id: number, officerId: number) => {
    const { data } = await api.put(`/wages/${id}/approve`, { officer_id: officerId });
    return data;
  },
  pay: async (id: number, paymentRef: string) => {
    const { data } = await api.put(`/wages/${id}/pay`, { payment_ref: paymentRef });
    return data;
  },
  getConfig: async (district: string) => {
    const { data } = await api.get(`/wages/config/${district}`);
    return data;
  },
  setConfig: async (config: any) => {
    const { data } = await api.post('/wages/config', config);
    return data;
  },
};

export const dashboard = {
  getStats: async (filters?: any) => {
    const { data } = await api.get('/dashboard/stats', { params: filters });
    return data;
  }
};

export const workProgress = {
  list: async (projectId?: number | string) => {
    const { data } = await api.get('/work-progress', { params: { project_id: projectId } });
    return data;
  },
  create: async (payload: any) => {
    const { data } = await api.post('/work-progress', payload);
    return data;
  },
  verify: async (id: number | string, payload: any) => {
    const { data } = await api.put(`/work-progress/${id}/verify`, payload);
    return data;
  }
};

export const approvals = {
  list: async (filters: any) => {
    // This is handled by projects.list or workProgress.list depending on type
    return []; 
  },
  update: async (id: number, payload: any, type: 'projects' | 'progress' = 'projects') => {
    // Relay to correct update path
    if (type === 'progress') {
      return workProgress.verify(id, payload);
    }
    const { data } = await api.put(`/projects/${id}/approve`, payload);
    return data;
  }
};

export const storage = {
  upload: async (bucket: string, path: string, file: Blob | File) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('bucket', bucket);
    formData.append('path', path);
    const { data } = await api.post('/storage/upload', formData);
    return data; // Returns { status, url, path }
  },
  getPublicUrl: (bucketOrPath: string, path?: string) => {
    const finalPath = path ? `${bucketOrPath}/${path}` : bucketOrPath;
    return `${API_URL}/storage/files/${finalPath}`;
  }
};

export default api;
