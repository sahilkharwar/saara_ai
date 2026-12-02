
import {
  apiRequest,
  setAccessToken,
} from "../../lib/api";

export interface User {
  id: string;
  email: string;
  display_name: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: User;
}

export interface RegisterPayload {
  email: string;
  password: string;
  display_name: string;
}

export interface LoginPayload {
  email: string;
  password: string;
}

export async function registerUser(
  payload: RegisterPayload
): Promise<AuthResponse> {
  const response = await apiRequest<AuthResponse>(
    "/auth/register",
    {
      method: "POST",
      body: payload,
    }
  );

  setAccessToken(response.access_token);

  return response;
}

export async function loginUser(
  payload: LoginPayload
): Promise<AuthResponse> {
  const response = await apiRequest<AuthResponse>(
    "/auth/login",
    {
      method: "POST",
      body: payload,
    }
  );

  setAccessToken(response.access_token);

  return response;
}

export async function getCurrentUser(): Promise<User> {
  return apiRequest<User>("/auth/me");
}
