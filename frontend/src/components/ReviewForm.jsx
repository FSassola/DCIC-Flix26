import { useState } from 'react';
import { Loader2, Lock, Send, Star } from 'lucide-react';
import { createReview } from '../api/graphql';
import { useApp } from '../context/AppContext';

export default function ReviewForm({ movieId, onReviewAccepted }) {
  const { userId, systemStatus, addToast, t } = useApp();
  const [rating, setRating] = useState(0);
  const [hoveredRating, setHoveredRating] = useState(0);
  const [comment, setComment] = useState('');
  const [validationError, setValidationError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const isDisabled = !systemStatus.ready || submitting;
  const displayRating = hoveredRating || rating;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!systemStatus.ready) return;

    if (rating < 1 || rating > 5) {
      setValidationError(t('reviewForm.ratingRequired'));
      return;
    }

    setValidationError('');
    setSubmitting(true);

    try {
      const result = await createReview({
        movieId,
        userId,
        rating,
        comment,
      });

      if (result?.accepted) {
        addToast(t('reviewForm.successToast'), 'success', 5500);
        setRating(0);
        setHoveredRating(0);
        setComment('');
        if (typeof onReviewAccepted === 'function') {
          onReviewAccepted();
        }
      } else {
        addToast(result?.message || t('reviewForm.errorToast'), 'error');
      }
    } catch (err) {
      addToast(err.message || t('reviewForm.errorToast'), 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-2xl border border-white/10 bg-[#14141a] p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-bold text-white sm:text-lg">
          {t('reviewForm.title', { userId })}
        </h3>
        {!systemStatus.ready && (
          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-300">
            <Lock className="h-3.5 w-3.5" />
            {t('system.stateLabel')}: {systemStatus.state}
          </span>
        )}
      </div>

      {!systemStatus.ready && (
        <p className="mt-2 text-xs text-amber-200/80 sm:text-sm">
          {t('reviewForm.disabledNotReady')}
        </p>
      )}

      {/* Selector de estrellas 1..5 */}
      <div className="mt-4">
        <label className="block text-xs font-semibold uppercase tracking-wider text-zinc-400">
          {t('reviewForm.ratingLabel')}
        </label>
        <div
          className="mt-2 flex items-center gap-1.5"
          onMouseLeave={() => setHoveredRating(0)}
        >
          {[1, 2, 3, 4, 5].map((value) => {
            const filled = value <= displayRating;
            return (
              <button
                key={value}
                type="button"
                disabled={isDisabled}
                onMouseEnter={() => !isDisabled && setHoveredRating(value)}
                onClick={() => {
                  setRating(value);
                  setValidationError('');
                }}
                aria-label={`${value} / 5`}
                className="rounded-md p-1 transition-transform hover:scale-110 focus:outline-none focus-visible:ring-2 focus-visible:ring-[#e50914] disabled:cursor-not-allowed disabled:opacity-45"
              >
                <Star
                  className={`h-7 w-7 transition-colors ${
                    filled
                      ? 'fill-amber-400 text-amber-400'
                      : 'fill-transparent text-zinc-600 hover:text-zinc-400'
                  }`}
                />
              </button>
            );
          })}
          {rating > 0 && (
            <span className="ml-2 text-sm font-semibold text-amber-400">{rating}/5</span>
          )}
        </div>
        {validationError && (
          <p className="mt-1.5 text-xs font-medium text-red-400">{validationError}</p>
        )}
      </div>

      {/* Comentario */}
      <div className="mt-4">
        <label
          htmlFor="review-comment"
          className="block text-xs font-semibold uppercase tracking-wider text-zinc-400"
        >
          {t('reviewForm.commentLabel')}
        </label>
        <textarea
          id="review-comment"
          rows={3}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          disabled={isDisabled}
          placeholder={t('reviewForm.commentPlaceholder')}
          className="mt-2 w-full rounded-xl border border-white/10 bg-[#0b0b0f] px-3.5 py-2.5 text-sm text-zinc-100 placeholder-zinc-500 focus:border-[#e50914] focus:outline-none focus:ring-1 focus:ring-[#e50914] disabled:cursor-not-allowed disabled:opacity-50"
        />
      </div>

      <div className="mt-4 flex justify-end">
        <button
          type="submit"
          disabled={isDisabled}
          className="inline-flex items-center gap-2 rounded-lg bg-[#e50914] px-5 py-2.5 text-sm font-semibold text-white transition-all hover:bg-[#f6121d] active:scale-[0.98] disabled:cursor-not-allowed disabled:bg-zinc-700 disabled:text-zinc-400"
        >
          {submitting ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Send className="h-4 w-4" />
          )}
          {submitting ? t('reviewForm.submitting') : t('reviewForm.submit')}
        </button>
      </div>
    </form>
  );
}
