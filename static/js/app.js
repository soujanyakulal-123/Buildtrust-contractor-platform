// Star rating selector
document.addEventListener('DOMContentLoaded', function() {
  const stars = document.querySelectorAll('.star-btn');
  const ratingInput = document.getElementById('rating-input');

  stars.forEach(function(star) {
    star.addEventListener('click', function() {
      const value = this.getAttribute('data-value');
      if (ratingInput) ratingInput.value = value;

      stars.forEach(function(s) {
        s.classList.remove('active');
      });

      stars.forEach(function(s) {
        if (parseInt(s.getAttribute('data-value')) <= parseInt(value)) {
          s.classList.add('active');
        }
      });
    });
  });

  // Image preview before upload
  const photoInput = document.getElementById('photo-input');
  const preview = document.getElementById('photo-preview');

  if (photoInput && preview) {
    photoInput.addEventListener('change', function() {
      preview.innerHTML = '';
      const files = this.files;
      for (let i = 0; i < files.length; i++) {
        const reader = new FileReader();
        reader.onload = function(e) {
          const img = document.createElement('img');
          img.src = e.target.result;
          img.style.cssText =
            'width:100px; height:100px; object-fit:cover;' +
            'border-radius:4px; border:1px solid rgba(255,255,255,0.1)';
          preview.appendChild(img);
        };
        reader.readAsDataURL(files[i]);
      }
    });
  }
});
// ── Password show/hide toggle ────────────────────────────
document.addEventListener('DOMContentLoaded', function() {

  // Find all password fields and wrap them
  document.querySelectorAll('input[type="password"]').forEach(function(input) {

    // Create wrapper div
    var wrapper = document.createElement('div');
    wrapper.style.cssText = 'position:relative; display:block;';

    // Insert wrapper before input
    input.parentNode.insertBefore(wrapper, input);
    wrapper.appendChild(input);

    // Make input full width inside wrapper
    input.style.paddingRight = '44px';

    // Create toggle button
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.innerHTML = '👁';
    btn.style.cssText = [
      'position:absolute',
      'right:10px',
      'top:50%',
      'transform:translateY(-50%)',
      'background:none',
      'border:none',
      'cursor:pointer',
      'font-size:16px',
      'opacity:0.4',
      'padding:4px',
      'line-height:1',
      'transition:opacity 0.2s',
      'user-select:none',
      'z-index:10',
    ].join(';');

    btn.addEventListener('mouseover', function() {
      this.style.opacity = '0.8';
    });

    btn.addEventListener('mouseout', function() {
      this.style.opacity = isVisible(input) ? '1' : '0.4';
    });

    btn.addEventListener('click', function() {
      if (input.type === 'password') {
        input.type = 'text';
        btn.innerHTML = '🙈';
        btn.style.opacity = '1';
      } else {
        input.type = 'password';
        btn.innerHTML = '👁';
        btn.style.opacity = '0.4';
      }
    });

    wrapper.appendChild(btn);
  });

  function isVisible(input) {
    return input.type === 'text';
  }

});