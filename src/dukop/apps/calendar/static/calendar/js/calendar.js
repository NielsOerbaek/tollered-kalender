/*
Zero-framework JS stuff
*/

function closeAll() {
  document.getElementById('js-overlay').classList.remove('js-active');
  document.getElementById('js-lock-body').classList.remove('js-active');
  var allActive = document.getElementsByClassName('js-active');

  Array.prototype.forEach.call(allActive, function (el) {
    el.classList.remove('js-active');
  });
}

function ready(event) {
  $("input.share-text-input").focus(select_all);
  $("input.share-text-input").click(select_all);

  function select_all() {
     $(this).select();
     $(this).attr("readonly", true);
  }

  function copy() {
     var copyText = document.querySelector("input.share-text-input");
     copyText.select();
     document.execCommand("copy");
   }

  if (document.querySelector(".js-copy")) {
     document.querySelector(".js-copy").addEventListener("click", copy);
  }

  paginator_select = document.getElementById('paginator');
  if (paginator_select) {
    paginator_select.addEventListener('change', (event) => {
      window.location.assign(
        document.querySelector('#paginator option:checked').value
      );
    });
  }

  function addEventListenerList(list, event, fn) {
    for (var i = 0, len = list.length; i < len; i++) {
      list[i].addEventListener(event, fn, false);
    }
  }

  function toggleActive() {
    var dataElement = this.dataset.element;
    var group = document.getElementsByClassName(this.dataset.group);
    var element = document.getElementById(dataElement);
    element.classList.toggle('js-active');
  }

  var listJsToggle = document.getElementsByClassName('js-toggle');
  addEventListenerList(listJsToggle, 'click', toggleActive);


  // For the now removed "now" widget on front page
  /*
  var now = new Date();
  var nowElement = document.getElementById('timeline__now');
  var timeAsNumber = now.getHours() + (now.getMinutes() / 60);
  nowElement.style.marginLeft = (timeAsNumber - 8) * 6.25 + '%';
  */

  // clean up event binding
  window.removeEventListener('htmx:load', ready);
}

// bind to the load event
document.body.addEventListener('htmx:load', ready);

/*
document.onkeydown = function (evt) {
  evt = evt || window.event;
  var isEscape = false;
  if ("key" in evt) {
    isEscape = (evt.key == "Escape" || evt.key == "Esc");
  } else {
    isEscape = (evt.keyCode == 27);
  }
  if (isEscape) {
    closeAll();
  }
};
*/
