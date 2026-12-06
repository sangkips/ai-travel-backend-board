import { useMutation } from "@apollo/client/react";
import { useCallback } from "react";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";

// The API's limits (api/src/services/photo_service.py), checked here too so nothing is posted in vain.
const MAX_PHOTO_BYTES = 10 * 1024 * 1024;
export const MAX_PHOTOS_PER_REVIEW = 10;
const PHOTO_CONTENT_TYPES = ["image/jpeg", "image/png", "image/webp"];

/** What's wrong with these Photos before any is uploaded, or null. */
export function photoProblem(files: File[], alreadyOnReview = 0): string | null {
  if (alreadyOnReview + files.length > MAX_PHOTOS_PER_REVIEW) {
    return `A Review can have at most ${MAX_PHOTOS_PER_REVIEW} Photos`;
  }
  const wrongType = files.find((file) => !PHOTO_CONTENT_TYPES.includes(file.type));
  if (wrongType) return `${wrongType.name} isn't a JPEG, PNG or WebP image`;
  const empty = files.find((file) => file.size === 0);
  if (empty) return `${empty.name} is empty`;
  const tooBig = files.find((file) => file.size > MAX_PHOTO_BYTES);
  if (tooBig) return `${tooBig.name} is over 10 MB`;
  return null;
}

/** Storage refused or never got the file (the API's own refusals come back as GraphQL errors). */
class UploadFailed extends Error {}

/** "gate.jpg couldn't be added: <why>.", in words for the reviewer (one full stop, whatever the reason ends with). */
export function photoFailure(fileName: string, failure: unknown): string {
  const why = failure instanceof UploadFailed ? failure.message : errorMessage(failure);
  return `${fileName} couldn't be added: ${why}${/[.!?]$/.test(why) ? "" : "."}`;
}

const RequestPhotoUploadDocument = graphql(`
  mutation RequestPhotoUpload($reviewId: UUID!, $contentType: String!) {
    requestPhotoUpload(reviewId: $reviewId, contentType: $contentType) {
      photoId
      uploadUrl
    }
  }
`);

const CancelPhotoUploadDocument = graphql(`
  mutation CancelPhotoUpload($photoId: UUID!) {
    cancelPhotoUpload(photoId: $photoId)
  }
`);

const ConfirmPhotoUploadDocument = graphql(`
  mutation ConfirmPhotoUpload($photoId: UUID!) {
    confirmPhotoUpload(photoId: $photoId) {
      id
      moderationStatus
      moderationReason
    }
  }
`);

/**
 * Adds a Photo to your Review: asks the API for an upload URL, PUTs the file straight to storage (only that
 * request leaves for another origin), then confirms it so the worker screens it.
 */
export function useUploadPhoto() {
  const [request] = useMutation(RequestPhotoUploadDocument);
  const [confirm] = useMutation(ConfirmPhotoUploadDocument);
  const [cancel] = useMutation(CancelPhotoUploadDocument);
  return useCallback(
    async (reviewId: string, file: File) => {
      const { data } = await request({ variables: { reviewId, contentType: file.type } });
      if (!data) throw new Error("No upload URL");
      const { photoId, uploadUrl } = data.requestPhotoUpload;
      // The URL is signed for this Content-Type.
      // A Photo that failed to go in would count toward the Review's 10 until the hourly cleanup: give it up,
      // without making the reviewer wait for that too (if it fails, the cleanup still removes the Photo; if
      // the Photo was confirmed after all, the API keeps it).
      const giveUp = () => void cancel({ variables: { photoId } }).catch(() => {});
      let put: Response;
      try {
        put = await fetch(uploadUrl, { method: "PUT", body: file, headers: { "Content-Type": file.type } });
      } catch {
        giveUp();
        throw new UploadFailed("the upload didn't go through. Check your connection and try again");
      }
      if (!put.ok) {
        giveUp();
        throw new UploadFailed("storage refused the upload. Try again");
      }
      let confirmed;
      try {
        confirmed = await confirm({ variables: { photoId } });
      } catch (failure) {
        giveUp();
        throw failure;
      }
      const photo = confirmed.data?.confirmPhotoUpload;
      // An empty or oversized file is Rejected at once, while the reviewer is still here to be told.
      if (photo?.moderationStatus === "REJECTED") throw new UploadFailed(photo.moderationReason ?? "it was refused");
      return photo;
    },
    [request, confirm, cancel],
  );
}
