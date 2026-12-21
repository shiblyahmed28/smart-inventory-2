import { screen } from '@testing-library/react';
import { renderApp } from '@/test/render';
import { Component as NotFound } from './NotFoundPage';
import { Component as Placeholder } from './PlaceholderPage';

describe('other pages', () => {
  it('404 page offers a way back', () => {
    renderApp(<NotFound />);
    expect(screen.getByText('Page not found')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /back to the dashboard/i })).toHaveAttribute(
      'href',
      '/',
    );
  });

  it('placeholder pages say they are coming', () => {
    renderApp(<Placeholder />, '/stock');
    expect(screen.getByText('Stock enquiry')).toBeInTheDocument();
    expect(screen.getAllByText('Coming soon').length).toBeGreaterThan(0);
  });
});
