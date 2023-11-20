$(".toggle-checkbox-autosubmit").change(function () {
    $(this).parentsUntil("form").parent().delay(1000).submit();
});
