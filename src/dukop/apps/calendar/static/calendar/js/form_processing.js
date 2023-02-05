$(document).ready(function() {
    $('.formset-add-link').click(function() {
        $(this).parents(".formset--element").next().show('fast');
    });
    $('.formset-remove-link').click(function() {
        $(this).parents(".formset--element").hide('fast');
        $(this).parents(".formset--element").find("input[name=*DELETE]").prop('checked', true);
    });


    // Re-enable buttons, since on history.back() and such, the buttons will
    // appear already disabled, which is undesirable in case of a failure
    // during submission
    $('.event__form button[type=submit]').attr("disabled", false);

    $('.event__form').submit(function(){
        $('.event__form button[type=submit]').attr("disabled", true);
        $('.event__form button[type=submit]').text(gettext("Please wait..."));
    });

});


// https://stackoverflow.com/a/54574537/405682
var isSubmitting = false;

$(document).ready(function () {
    $('form').submit(function(){
        isSubmitting = true;
    });

    $('form').data('initial-state', $('form').serialize());

    $(window).on('beforeunload', function() {
        if (!isSubmitting && $('form').serialize() != $('form').data('initial-state')){
            return 'You have unsaved changes which will not be saved.';
        }
    });

    // Capture changes on start times and fill in end time if it isn't "user defined"
    $('.event_form_datetime input[type=date][name*=start]').on('change', function(event) {
        // Capture start date when chosen
        var start_date = event.target.value;
        $(event.target).data("user-defined", start_date);
        var end_sibling = $(event.target).parentsUntil("table").find("input[type=date][name*=end]").first();
        if (! end_sibling.data("user-defined")) {
          end_sibling.val(start_date);
        }
    });


    // Capture end date when chosen
    $('.event_form_datetime input[type=date][name*=end]').on('change', function(event) {
        var end_date = event.target.value;
        $(event.target).data("user-defined", end_date);
    });

    // Add :00 when choosing an hour
    $('.event_form_datetime select[name*=hour]').on('change', function(event) {
        var minuteElementName = event.target.name.split('_')[0]+"_1_minute"
        // ... only if no minute-choice has been made already
        if(!$('select[name="'+minuteElementName+'"]').val()){
            minuteElementChild = $('select[name="'+minuteElementName+'"] > option')
            minuteElementChild[1].setAttribute('selected','')
        }
    })
});
